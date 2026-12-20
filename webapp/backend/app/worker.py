"""Single-process serial worker for persisted MongoDB research jobs."""

from __future__ import annotations

import builtins
import contextlib
import copy
import io
import logging
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId
from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import PyMongoError

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from app.database import close_mongodb, connect_to_mongodb, ensure_indexes, get_database
from app.conversation_tasks import session_file_for_job
from app.delivery import paper_has_content, paper_is_deliverable, stage_failure_message, user_facing_warnings
from app.settings import settings
from config import SETTINGS as PIPELINE_SETTINGS
from modules import core
from modules import pipeline


def now_utc():
    return datetime.now(timezone.utc)


def public_paper(session: dict) -> dict | None:
    paper = session.get("paper")
    if not paper:
        return None
    return {
        "title": paper.get("title", "Research paper"),
        "abstract": paper.get("abstract", ""),
        "keywords": paper.get("keywords", []),
        "sections": paper.get("sections", []),
        "references": paper.get("references", []),
        "limited_evidence": bool(paper.get("limited_evidence")),
        "quality_status": session.get("quality_status", "draft_needs_review"),
        "issues": session.get("paper_issues", []),
    }


def paper_job_status(paper: dict | None, quality: str) -> str:
    if not paper_has_content(paper):
        return "failed"
    if quality == "passed" and paper_is_deliverable(paper):
        return "completed"
    return "draft_needs_review"


def build_supported_fallback_paper(session: dict) -> dict | None:
    """Build a conservative manuscript only from claims already validated as supported."""
    usable = pipeline.ClaimStore(session.get("claims", [])).usable_claims()
    sources = {
        source.get("source_id"): source
        for source in session.get("sources", [])
        if source.get("source_id") and source.get("status") == "selected"
    }
    claims = [claim for claim in usable if claim.get("source_id") in sources]
    if not claims:
        return None

    by_id = {claim.get("claim_id"): claim for claim in claims if claim.get("claim_id")}
    outline = session.get("outline") or {}
    sections: list[dict] = []
    used: set[str] = set()
    for plan in outline.get("sections", []):
        sentences = []
        for claim_id in plan.get("claim_ids", []):
            claim = by_id.get(claim_id)
            if not claim or claim_id in used:
                continue
            sentence_text = str(claim.get("text") or "").strip()
            if not sentence_text:
                continue
            sentences.append({
                "sentence_id": f"{plan.get('section_id', 'evidence')}-fallback-{len(sentences) + 1}",
                "text": sentence_text,
                "kind": "factual",
                "claim_ids": [claim_id],
                "citation_numbers": [],
                "paragraph": 1,
            })
            used.add(claim_id)
        if sentences:
            sections.append({
                "section_id": plan.get("section_id") or f"evidence-{len(sections) + 1}",
                "heading": plan.get("heading") or "Evidence synthesis",
                "purpose": plan.get("purpose") or "Synthesize supported findings",
                "sentences": sentences,
            })

    remaining = [claim for claim in claims if claim.get("claim_id") not in used]
    if remaining:
        sections.append({
            "section_id": f"evidence-{len(sections) + 1}",
            "heading": "Additional supported findings",
            "purpose": "Present validated findings not assigned to an outline section",
            "sentences": [
                {
                    "sentence_id": f"fallback-{index}",
                    "text": str(claim.get("text") or "").strip(),
                    "kind": "factual",
                    "claim_ids": [claim["claim_id"]],
                    "citation_numbers": [],
                    "paragraph": 1,
                }
                for index, claim in enumerate(remaining, 1)
                if str(claim.get("text") or "").strip()
            ],
        })
    sections = [section for section in sections if section.get("sentences")]
    if not sections:
        return None

    used_source_ids = {claim["source_id"] for section in sections for sentence in section["sentences"] for claim in [by_id[cid] for cid in sentence["claim_ids"]]}
    paper_sources = [sources[source_id] for source_id in used_source_ids if source_id in sources]
    refs: list[dict] = []
    reference_numbers: dict[str, int] = {}
    for section in sections:
        for sentence in section["sentences"]:
            for claim_id in sentence["claim_ids"]:
                source_id = by_id[claim_id]["source_id"]
                if source_id not in reference_numbers:
                    source = sources[source_id]
                    reference_numbers[source_id] = len(refs) + 1
                    complete = bool(
                        source.get("title")
                        and source.get("authors")
                        and source.get("year")
                        and (source.get("venue") or source.get("doi") or source.get("url"))
                    )
                    refs.append({
                        "number": reference_numbers[source_id],
                        "source_id": source_id,
                        "ieee": pipeline.format_reference(source),
                        "complete": complete,
                        "warnings": [] if complete else ["Some source metadata needs review."],
                    })
                number = reference_numbers[source_id]
                if number not in sentence["citation_numbers"]:
                    sentence["citation_numbers"].append(number)

    topic = session.get("topic") or "the selected research topic"
    headings = ", ".join(section["heading"] for section in sections)
    abstract = (
        f"This evidence-based draft reviews {topic}. It synthesizes {len(claims)} validated claims "
        f"from {len(paper_sources)} selected academic sources, organized into {headings}. "
        "The draft uses claims retained by the evidence-validation stage. The retrieved source set may not include all relevant research, and the references should be checked against the original publications."
    )
    return {
        "title": outline.get("title") or f"Evidence Review: {topic}",
        "abstract": abstract,
        "keywords": outline.get("keywords", []),
        "sections": sections,
        "references": refs,
        "sources": paper_sources,
        "claims": claims,
        "limited_evidence": True,
        "quality_status": "draft_needs_review",
        "issues": [{"code": "SAFE_FALLBACK_DRAFT", "severity": "review"}],
    }


def set_stage(job_id: ObjectId, stage: str, state: str, current: str | None):
    db = get_database()
    db.research_jobs.update_one(
        {"_id": job_id},
        {"$set": {f"stages.{stage}": state, "current_stage": current, "updated_at": now_utc()}},
    )


def evidence_input(job_id: ObjectId, prompt: str) -> str:
    """Pause at the evidence gate until the owning user submits a decision."""
    db = get_database()
    db.research_jobs.update_one(
        {"_id": job_id},
        {"$set": {
            "status": "waiting_for_user",
            "stages.gate": "waiting_for_user",
            "evidence_gate": {"message": prompt[:1200]},
            "updated_at": now_utc(),
        }},
    )
    while True:
        job = db.research_jobs.find_one({"_id": job_id}, {"decision": 1})
        decision = (job or {}).get("decision")
        if decision in {"continue", "stop"}:
            db.research_jobs.update_one(
                {"_id": job_id},
                {"$set": {"status": "running", "stages.gate": "running", "updated_at": now_utc()}},
            )
            return "yes" if decision == "continue" else "no"
        time.sleep(2)


def _new_session(job: dict) -> dict:
    cfg = dict(PIPELINE_SETTINGS)
    cfg["STATE_DIR"] = str(settings.web_state_dir / str(job["_id"]))
    return {
        "session_id": "web-" + str(job["_id"]),
        "created_at": now_utc().isoformat(),
        "topic": job["topic"],
        "settings": cfg,
        "stage_status": {name: "pending" for name in pipeline.STAGES},
        "sources": [], "claims": [], "outline": None, "paper": None,
        "versions": {}, "chat_history": [], "edit_log": [], "edit_records": [],
        "token_usage": {"prompt": 0, "completion": 0, "total": 0, "calls": 0},
        "warnings": [], "report": None, "elapsed_seconds": 0,
    }


def _revision_snapshot(paper: dict) -> dict:
    return copy.deepcopy(paper)


def _record_revision(db, conversation_id, paper, quality, reason, changed_sections=None):
    conversation = db.conversations.find_one({"_id": conversation_id}, {"revision_number": 1}) or {}
    revision = int(conversation.get("revision_number", 0)) + 1
    db.paper_revisions.insert_one({
        "conversation_id": conversation_id,
        "revision_number": revision,
        "paper": _revision_snapshot(paper),
        "quality_status": quality,
        "reason": reason,
        "changed_sections": changed_sections or [],
        "created_at": now_utc(),
    })
    db.conversations.update_one({"_id": conversation_id}, {"$set": {"revision_number": revision, "updated_at": now_utc()}})
    return revision


def _answer_paper_question(session: dict, question: str, conversation_history: list[dict] | None = None) -> str:
    paper = session.get("paper") or {}
    claim_map = {c.get("claim_id"): c for c in pipeline.ClaimStore(session.get("claims", [])).usable_claims()}
    source_map = {s.get("source_id"): s for s in session.get("sources", [])}
    evidence = []
    for section in paper.get("sections", []):
        for sentence in section.get("sentences", []):
            ids = sentence.get("claim_ids", [])
            claims = [claim_map[cid] for cid in ids if cid in claim_map]
            refs = sentence.get("citation_numbers", [])
            for claim in claims:
                source = source_map.get(claim.get("source_id"), {})
                evidence.append({"section": section.get("heading"), "statement": claim.get("text"), "citation_numbers": refs, "source_title": source.get("title"), "year": source.get("year"), "url": source.get("url") or source.get("text_url")})
    section_text=[];remaining=30000
    for section in paper.get("sections", []):
        text="\n".join(str(sentence.get("text", "")).strip()+(" "+"".join(f"[{number}]" for number in sentence.get("citation_numbers", [])) if sentence.get("citation_numbers") else "") for sentence in section.get("sentences", []) if str(sentence.get("text", "")).strip())
        chunk=(f"## {section.get('heading', 'Section')}\n{text}")[:remaining]
        if chunk:section_text.append(chunk);remaining-=len(chunk)
        if remaining<=0:break
    history=[{"role":str(item.get("role")),"content":str(item.get("content", ""))[:3000]} for item in (conversation_history or [])[-8:] if item.get("role") in ("user", "assistant")]
    context = {"abstract": paper.get("abstract", ""), "sections": section_text, "references": paper.get("references", []), "supported_evidence": evidence[:200], "recent_conversation": history}
    answer = str(core.ask_llm("Paper conversation", "Answer the user's latest question using the supplied paper and supported evidence. Use recent conversation only to understand references such as ‘that’ or ‘your previous answer’; paper claims must come from the supplied manuscript/evidence. If the answer is not supported by the context, say so plainly. Do not invent facts, sources, or citation numbers. Add inline [n] citations only when supported by supplied evidence and references. Write in a polished, professional, direct tone. Keep the answer focused. Use Markdown only when it improves readability. Return valid Markdown, not HTML.", f"Paper context:\n{__import__('json').dumps(context, ensure_ascii=False, default=str)}\n\nLatest question: {question}", "fast", 1400, 0, False)).strip()
    allowed = {int(ref.get("number")) for ref in paper.get("references", []) if str(ref.get("number", "")).isdigit()}
    return re.sub(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]", lambda m: m.group(0) if all(int(n) in allowed for n in re.findall(r"\d+", m.group(1))) else "", answer)


def process_conversation_action(job: dict) -> None:
    """Handle a question or targeted draft edit without running discovery stages."""
    db = get_database()
    conv_id, task_id = job["conversation_id"], job["_id"]
    conversation = db.conversations.find_one({"_id": conv_id, "user_id": job["user_id"]})
    base = db.research_jobs.find_one({"_id": job["parent_job_id"], "user_id": job["user_id"]})
    message = db.conversation_messages.find_one({"_id": job["message_id"], "conversation_id": conv_id})
    try:
        if not conversation or not base or not message:
            raise RuntimeError("The conversation or draft could not be found.")
        if int(conversation.get("revision_number", 0)) != int(job.get("base_revision_number", 0)):
            raise RuntimeError("The draft changed before this request started. Refresh the conversation and try again.")
        session_path = base.get("session_path") or session_file_for_job(settings.web_state_dir, base["_id"])
        session = core.load_state(session_path)
        # MongoDB is the durable source for follow-up state across worker
        # restarts or service instances. Keep compatibility with sessions
        # created before this field existed.
        if "pending_clarification" in conversation:
            if conversation.get("pending_clarification"):
                session["pending_clarification"] = conversation["pending_clarification"]
            else:
                session.pop("pending_clarification", None)
        action = job.get("action", "auto")
        if action == "question":
            prior_messages=list(db.conversation_messages.find({"conversation_id":conv_id,"_id":{"$ne":message["_id"]},"status":"complete"},{"role":1,"content":1,"created_at":1}).sort("created_at",-1).limit(8))
            prior_messages.reverse()
            reply = _answer_paper_question(session, job["message"], prior_messages)
            changed = False
            changed_sections = []
        else:
            command = job["message"]
            if action == "undo":
                command = "undo"
            elif action == "add_evidence" and not any(term in command.lower() for term in ("add more", "find more", "search for more")):
                command = "find more " + command
            result = pipeline.edit(command, session, force_edit=(action == "edit"))
            pending_update = {"$set": {"updated_at": now_utc()}}
            if session.get("pending_clarification"):
                pending_update["$set"]["pending_clarification"] = session["pending_clarification"]
            else:
                pending_update["$unset"] = {"pending_clarification": ""}
            try:
                db.conversations.update_one({"_id": conv_id}, pending_update)
            except PyMongoError as exc:
                # The pipeline session is also saved to disk; a Mongo hiccup
                # should not turn a completed paper edit into a false failure.
                logging.warning("PaperPilot could not sync pending chat state (%s).", type(exc).__name__)
            changed = bool(result.get("applied"))
            reply = str(result.get("message") or ("The draft was updated." if changed else "I could not apply that change. The draft is unchanged."))
            changed_sections = result.get("changed_section_ids", [])
            if changed:
                pipeline.number_references(session["paper"])
                session["markdown"] = pipeline.render_markdown(session["paper"])
                core.save_state(session)
        db.conversation_messages.update_one({"_id": message["_id"]}, {"$set": {"status": "complete"}})
        db.conversation_messages.insert_one({"_id": ObjectId(), "conversation_id": conv_id, "user_id": job["user_id"], "role": "assistant", "content": reply[:12000], "action": action, "task_id": task_id, "status": "complete", "created_at": now_utc()})
        if changed:
            paper = public_paper(session)
            quality = session.get("quality_status", "draft_needs_review")
            artifact = None
            try:
                settings.artifact_dir.mkdir(parents=True, exist_ok=True)
                destination = settings.artifact_dir / f"{base['_id']}.docx"
                with contextlib.redirect_stdout(io.StringIO()):
                    saved = pipeline.export_docx(session["paper"], str(destination))
                if saved and Path(saved).is_file():
                    artifact = str(Path(saved).resolve())
            except Exception as exc:
                logging.warning("PaperPilot could not refresh the DOCX after an edit (%s).", type(exc).__name__)
            db.research_jobs.update_one({"_id": base["_id"]}, {"$set": {"paper": paper, "quality_status": quality, "status": paper_job_status(paper, quality), "docx_path": artifact, "updated_at": now_utc()}})
            try:
                revision = _record_revision(db, conv_id, paper, quality, action, changed_sections)
                db.paper_revisions.update_one({"conversation_id": conv_id, "revision_number": revision}, {"$set": {"action_job_id": task_id}})
            except PyMongoError as exc:
                # A revision-history write must not turn an already-saved draft edit into a failed action.
                logging.warning("PaperPilot saved the draft edit but could not archive its revision (%s).", type(exc).__name__)
        db.research_jobs.update_one({"_id": task_id}, {"$set": {"status": "completed", "updated_at": now_utc(), "changed": changed}})
    except Exception as exc:
        logging.warning("PaperPilot conversation action failed (%s).", type(exc).__name__)
        db.conversation_messages.update_one({"_id": job.get("message_id")}, {"$set": {"status": "complete"}})
        db.conversation_messages.insert_one({"_id": ObjectId(), "conversation_id": conv_id, "user_id": job["user_id"], "role": "assistant", "content": "I couldn’t complete that request. The saved draft is unchanged. Please try a more specific instruction.", "action": job.get("action"), "task_id": task_id, "status": "complete", "created_at": now_utc()})
        db.research_jobs.update_one({"_id": task_id}, {"$set": {"status": "failed", "error": "Conversation action could not be completed.", "updated_at": now_utc()}})
    finally:
        db.conversations.update_one({"_id": conv_id, "active_action_job_id": task_id}, {"$set": {"active_action_job_id": None, "updated_at": now_utc()}})
        core.bind_session(None)


def process_job(job: dict) -> None:
    job_id = job["_id"]
    db = get_database()
    session = _new_session(job)
    core.bind_session(session)
    core.save_state(session)
    original_input = builtins.input
    recovered_after = None
    try:
        builtins.input = lambda prompt="": evidence_input(job_id, str(prompt))
        for stage in pipeline.STAGES:
            set_stage(job_id, stage, "running", stage)
            session["stage_status"][stage] = "running"
            core.save_state(session)
            try:
                # Pipeline output can include raw provider data; only structured states reach the API.
                with contextlib.redirect_stdout(io.StringIO()):
                    pipeline.run_stage(session, stage)
            except Exception as exc:
                if stage in {"write", "check", "cite", "assemble", "report"}:
                    recovered_after = stage
                    session["stage_status"][stage] = "failed"
                    session.setdefault("warnings", []).append(
                        f"The {stage} stage needs review; a conservative draft will be assembled from validated evidence."
                    )
                    logging.warning("PaperPilot stage %s could not finish (%s); attempting evidence-based draft recovery.", stage, type(exc).__name__)
                    core.save_state(session)
                    db.research_jobs.update_one(
                        {"_id": job_id},
                        {"$set": {
                            f"stages.{stage}": "failed",
                            "warnings": user_facing_warnings(session.get("warnings", [])),
                            "updated_at": now_utc(),
                        }},
                    )
                    break
                current = db.research_jobs.find_one({"_id": job_id}, {"decision": 1}) or {}
                decision = current.get("decision")
                if stage == "gate" and decision == "stop":
                    session["stage_status"][stage] = "stopped"
                    db.research_jobs.update_one({"_id": job_id}, {"$set": {"status": "stopped", "stages.gate": "stopped", "current_stage": None, "updated_at": now_utc(), "error": "The run was stopped at the evidence check."}})
                else:
                    session["stage_status"][stage] = "failed"
                    db.research_jobs.update_one({"_id": job_id}, {"$set": {"status": "failed", "stages." + stage: "failed", "current_stage": None, "updated_at": now_utc(), "warnings": user_facing_warnings(session.get("warnings", [])), "error": stage_failure_message(stage)}})
                core.save_state(session)
                return
            session["stage_status"][stage] = "done"
            core.save_state(session)
            db.research_jobs.update_one(
                {"_id": job_id},
                {"$set": {f"stages.{stage}": "done", "warnings": user_facing_warnings(session.get("warnings", [])), "updated_at": now_utc()}},
            )
        paper = public_paper(session)
        if not paper_is_deliverable(paper):
            fallback = build_supported_fallback_paper(session)
            if fallback:
                session["paper"] = fallback
                session["quality_status"] = "draft_needs_review"
                session["paper_issues"] = fallback["issues"]
                session.setdefault("warnings", []).append(
                    "A conservative review draft was assembled from claims validated against the selected sources."
                )
                paper = public_paper(session)

        if not paper_has_content(paper):
            logging.warning("PaperPilot job %s produced no manuscript content from its validated evidence.", job_id)
            db.research_jobs.update_one(
                {"_id": job_id},
                {"$set": {
                    "status": "failed",
                    "current_stage": None,
                    "paper": None,
                    "quality_status": "draft_needs_review",
                    "warnings": user_facing_warnings(session.get("warnings", [])),
                    "error": "PaperPilot could not assemble a paper from the available validated evidence. Try a more specific topic or run again.",
                    "updated_at": now_utc(),
                }},
            )
            return

        # The quality label never determines whether the manuscript is delivered.
        # Any non-passing or structurally incomplete result remains a visible draft.
        quality = session.get("quality_status", "draft_needs_review")
        deliverable = paper_is_deliverable(paper)
        if recovered_after or not deliverable:
            quality = "draft_needs_review"
        session["quality_status"] = quality
        if session.get("paper"):
            session["paper"]["quality_status"] = quality
        artifact_path = None
        if paper:
            settings.artifact_dir.mkdir(parents=True, exist_ok=True)
            candidate = settings.artifact_dir / f"{job_id}.docx"
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    saved = pipeline.export_docx(session["paper"], str(candidate))
                if saved and Path(saved).is_file():
                    artifact_path = str(Path(saved).resolve())
            except Exception:
                artifact_path = None
        final_status = paper_job_status(paper, quality)
        db.research_jobs.update_one(
            {"_id": job_id},
            {"$set": {
                "status": final_status,
                "current_stage": None,
                "warnings": user_facing_warnings(session.get("warnings", [])),
                "paper": paper,
                "quality_status": quality,
                "report_summary": (session.get("report") or {}).get("summary", {}),
                "docx_path": artifact_path,
                "updated_at": now_utc(),
            }},
        )
        db.research_jobs.update_one({"_id": job_id}, {"$set": {"session_path": core.save_state(session)}})
        revisions = getattr(db, "paper_revisions", None)
        if revisions is not None and not revisions.find_one({"conversation_id": job["conversation_id"]}):
            try:
                _record_revision(db, job["conversation_id"], paper, quality, "initial_draft")
            except PyMongoError as exc:
                logging.warning("PaperPilot delivered the draft but could not archive its first revision (%s).", type(exc).__name__)
        db.conversations.update_one({"_id": job["conversation_id"]}, {"$set": {"updated_at": now_utc()}})
    except Exception as exc:
        logging.error("PaperPilot job %s failed unexpectedly (%s).", job_id, type(exc).__name__)
        db.research_jobs.update_one(
            {"_id": job_id},
            {"$set": {"status": "failed", "current_stage": None, "error": "PaperPilot could not finish this research run. Please try again.", "updated_at": now_utc()}},
        )
    finally:
        builtins.input = original_input
        core.bind_session(None)


def run_worker() -> None:
    settings.web_state_dir.mkdir(parents=True, exist_ok=True)
    reconciled = False
    database_ready = False
    while True:
        try:
            if get_database() is None:
                connect_to_mongodb()
                ensure_indexes()
            db = get_database()
            if db is None:
                time.sleep(settings.worker_poll_seconds)
                continue
            if not database_ready:
                print("PaperPilot worker connected to MongoDB; polling research and conversation jobs.")
                database_ready = True
            if not reconciled:
                # The MVP runs one worker process, so these are jobs abandoned by its last run.
                abandoned = list(db.research_jobs.find({"status": "running", "task_type": "conversation_action"}, {"_id": 1, "conversation_id": 1, "message_id": 1, "user_id": 1}))
                for task in abandoned:
                    db.conversations.update_one({"_id": task["conversation_id"], "active_action_job_id": task["_id"]}, {"$set": {"active_action_job_id": None, "updated_at": now_utc()}})
                    if task.get("message_id"):
                        db.conversation_messages.update_one({"_id": task["message_id"]}, {"$set": {"status": "complete"}})
                    db.conversation_messages.insert_one({"_id": ObjectId(), "conversation_id": task["conversation_id"], "user_id": task["user_id"], "role": "assistant", "content": "The previous request was interrupted when PaperPilot restarted. Your saved draft is still available; you can send the request again.", "status": "complete", "created_at": now_utc()})
                db.research_jobs.update_many(
                    {"status": {"$in": ["running", "waiting_for_user"]}},
                    {"$set": {"status": "failed", "current_stage": None, "error": "The worker stopped before this run finished. Start a new run.", "updated_at": now_utc()}},
                )
                reconciled = True
            job = db.research_jobs.find_one_and_update(
                {"status": "queued"},
                {"$set": {"status": "running", "worker_id": str(uuid.uuid4()), "updated_at": now_utc()}},
                sort=[("created_at", ASCENDING)],
                return_document=ReturnDocument.AFTER,
            )
            if job:
                if job.get("task_type") == "conversation_action":
                    process_conversation_action(job)
                else:
                    process_job(job)
            else:
                time.sleep(settings.worker_poll_seconds)
        except PyMongoError as exc:
            close_mongodb()
            database_ready = False
            print(f"PaperPilot worker database unavailable ({type(exc).__name__}); retrying.")
            time.sleep(max(settings.worker_poll_seconds, 3))


if __name__ == "__main__":
    try:
        run_worker()
    except KeyboardInterrupt:
        close_mongodb()

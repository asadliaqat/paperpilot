"""PaperPilot HTTP API."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from pymongo import DESCENDING, ReturnDocument
from pymongo.errors import PyMongoError

from app import auth
from app.database import close_mongodb, connect_to_mongodb, database_status, ensure_indexes, get_database
from app.delivery import paper_has_content, paper_is_deliverable, user_facing_error, user_facing_warnings
from app.settings import settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Keep HTTP health routes available when Atlas is unavailable."""
    try:
        if connect_to_mongodb():
            ensure_indexes()
    except PyMongoError as exc:
        # Do not log a URI, username, password, or driver message that can contain them.
        print(f"PaperPilot MongoDB unavailable at startup ({type(exc).__name__}).")
    yield
    close_mongodb()


app = FastAPI(title="PaperPilot API", version="0.2.0", description="Web API for the PaperPilot research-paper application.", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Idempotency-Key"],
)


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class TopicRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=300)


class EvidenceDecision(BaseModel):
    decision: str = Field(pattern="^(continue|stop)$")


class ConversationMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    action: str = Field(default="auto", pattern="^(auto|question|edit|add_evidence|undo|new_topic)$")
    client_message_id: str = Field(min_length=8, max_length=80)


def _oid(value: str):
    try:
        return ObjectId(value)
    except Exception:
        raise HTTPException(status_code=404, detail="Resource not found.")


def _job_public(job: dict) -> dict:
    paper = job.get("paper")
    status_value = job["status"]
    error = user_facing_error(job.get("error"))
    if status_value in {"completed", "draft_needs_review"}:
        if not paper_has_content(paper):
            status_value = "failed"
            error = "This run did not save a manuscript. Start a new research run to generate one."
        elif status_value == "completed" and not paper_is_deliverable(paper):
            status_value = "draft_needs_review"
    return {
        "id": str(job["_id"]),
        "conversation_id": str(job["conversation_id"]),
        "topic": job["topic"],
        "status": status_value,
        "current_stage": job.get("current_stage"),
        "stages": job.get("stages", {}),
        "warnings": user_facing_warnings(job.get("warnings", [])),
        "evidence_gate": job.get("evidence_gate"),
        "quality_status": job.get("quality_status"),
        "error": error,
        "created_at": job["created_at"].isoformat(),
        "updated_at": job["updated_at"].isoformat(),
        "paper_available": paper_has_content(paper),
        "docx_available": bool(job.get("docx_path")),
    }


@app.get("/api/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "paperpilot-api"}


@app.get("/api/health/ready", tags=["health"])
def readiness_check():
    ready, reason = database_status()
    if not ready:
        return JSONResponse(status_code=503, content={"status": "not_ready", "reason": reason})
    return {"status": "ready", "database": settings.mongodb_database}


@app.post("/api/auth/signup", status_code=201, tags=["auth"])
def signup(payload: Credentials, response: Response):
    return {"user": auth.create_account(payload.email, payload.password, response)}


@app.post("/api/auth/login", tags=["auth"])
def login(payload: Credentials, response: Response):
    return {"user": auth.sign_in(payload.email, payload.password, response)}


@app.post("/api/auth/logout", tags=["auth"])
def logout(response: Response, session_token: str | None = Cookie(default=None, alias=settings.session_cookie_name)):
    return auth.sign_out(session_token, response)


@app.get("/api/auth/me", tags=["auth"])
def me(user: dict = Depends(auth.current_user)):
    return {"user": user}


@app.get("/api/conversations", tags=["research"])
def list_conversations(user: dict = Depends(auth.current_user), limit: int = 30):
    database = get_database()
    rows = database.conversations.find({"user_id": _oid(user["id"]), "deleting": {"$ne": True}}).sort("updated_at", DESCENDING).limit(max(1, min(limit, 100)))
    result = []
    for item in rows:
        job = database.research_jobs.find_one({"_id": item.get("latest_job_id"), "user_id": _oid(user["id"])}) if item.get("latest_job_id") else None
        status_value = "running" if item.get("active_action_job_id") else job.get("status") if job else "queued"
        result.append({"id": str(item["_id"]), "topic": item["topic"], "updated_at": item["updated_at"].isoformat(), "status": status_value, "job_id": str(job["_id"]) if job else None})
    return {"items": result}


def _remove_conversation_files(jobs: list[dict]) -> None:
    allowed_roots = [settings.artifact_dir.resolve(), settings.web_state_dir.resolve()]
    for job in jobs:
        for field in ("docx_path", "session_path"):
            raw_path = job.get(field)
            if not raw_path:
                continue
            path = Path(raw_path).resolve()
            if not any(root in path.parents for root in allowed_roots):
                continue
            if path.is_file():
                path.unlink()


@app.delete("/api/conversations/{conversation_id}", tags=["research"])
def delete_conversation(conversation_id: str, user: dict = Depends(auth.current_user)):
    database = get_database()
    owner, cid = _oid(user["id"]), _oid(conversation_id)
    conversation = database.conversations.find_one_and_update(
        {
            "_id": cid,
            "user_id": owner,
            "deleting": {"$ne": True},
            "$or": [{"active_action_job_id": None}, {"active_action_job_id": {"$exists": False}}],
        },
        {"$set": {"deleting": True}},
        return_document=ReturnDocument.AFTER,
    )
    if conversation is None:
        exists = database.conversations.find_one({"_id": cid, "user_id": owner}, {"active_action_job_id": 1})
        if exists and exists.get("active_action_job_id"):
            raise HTTPException(status_code=409, detail="This chat is still processing a request. Wait for it to finish before deleting it.")
        raise HTTPException(status_code=404, detail="Chat not found.")

    try:
        active_job = database.research_jobs.find_one(
            {"conversation_id": cid, "user_id": owner, "status": {"$in": ["queued", "running", "waiting_for_user"]}},
            {"_id": 1},
        )
        if active_job:
            database.conversations.update_one({"_id": cid, "user_id": owner}, {"$unset": {"deleting": ""}})
            raise HTTPException(status_code=409, detail="This chat is still processing research. Wait for it to finish before deleting it.")

        jobs = list(database.research_jobs.find({"conversation_id": cid, "user_id": owner}, {"docx_path": 1, "session_path": 1}))
        _remove_conversation_files(jobs)
        database.conversation_messages.delete_many({"conversation_id": cid})
        database.paper_revisions.delete_many({"conversation_id": cid})
        database.research_jobs.delete_many({"conversation_id": cid, "user_id": owner})
        database.conversations.delete_one({"_id": cid, "user_id": owner, "deleting": True})
    except HTTPException:
        raise
    except Exception:
        database.conversations.update_one({"_id": cid, "user_id": owner}, {"$unset": {"deleting": ""}})
        raise
    return {"deleted": True, "conversation_id": conversation_id}


@app.post("/api/research-jobs", status_code=202, tags=["research"])
def create_research_job(payload: TopicRequest, user: dict = Depends(auth.current_user), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    topic = " ".join(payload.topic.split())
    if len(topic) > 300:
        raise HTTPException(status_code=422, detail={"field": "topic", "message": "Topic must be 300 characters or fewer."})
    if len(topic) < 10 or len(topic.split()) < 3:
        raise HTTPException(status_code=422, detail={"field": "topic", "message": "Enter at least three words and ten characters."})
    database = get_database()
    owner = _oid(user["id"])
    key = idempotency_key or token_urlsafe(18)
    existing = database.research_jobs.find_one({"user_id": owner, "idempotency_key": key})
    if existing:
        return _job_public(existing)
    now = datetime.now(timezone.utc)
    conversation_id = ObjectId()
    job = {"_id": ObjectId(), "conversation_id": conversation_id, "user_id": owner, "idempotency_key": key, "topic": topic, "status": "queued", "current_stage": None, "stages": {name: "pending" for name in ["search", "relevance", "select", "extract", "gate", "claims", "validate", "outline", "write", "check", "cite", "assemble", "report"]}, "warnings": [], "created_at": now, "updated_at": now, "decision": None}
    job["session_path"] = str(settings.web_state_dir / str(job["_id"]) / f"web-{job['_id']}" / "session.json")
    database.conversations.insert_one({"_id": conversation_id, "user_id": owner, "topic": topic, "created_at": now, "updated_at": now, "latest_job_id": job["_id"], "revision_number": 0, "active_action_job_id": None})
    database.research_jobs.insert_one(job)
    return _job_public(job)


@app.get("/api/conversations/{conversation_id}", tags=["research"])
def get_conversation(conversation_id: str, user: dict = Depends(auth.current_user)):
    database = get_database()
    owner = _oid(user["id"])
    conversation = database.conversations.find_one({"_id": _oid(conversation_id), "user_id": owner, "deleting": {"$ne": True}})
    if conversation is None:
        raise HTTPException(status_code=404, detail="Resource not found.")
    job = database.research_jobs.find_one({"_id": conversation["latest_job_id"], "user_id": owner})
    messages = list(database.conversation_messages.find({"conversation_id": conversation["_id"]}).sort("created_at", DESCENDING).limit(200))
    messages.reverse()
    revisions = list(database.paper_revisions.find({"conversation_id": conversation["_id"]}, {"revision_number": 1}).sort("revision_number", -1).limit(1))
    public_messages = [{"id": str(m["_id"]), "role": m["role"], "content": m["content"], "action": m.get("action"), "status": m.get("status", "complete"), "created_at": m["created_at"].isoformat()} for m in messages]
    return {"conversation": {"id": str(conversation["_id"]), "topic": conversation["topic"], "revision_number": conversation.get("revision_number", 0), "active_action": str(conversation["active_action_job_id"]) if conversation.get("active_action_job_id") else None}, "job": _job_public(job) if job else None, "messages": public_messages, "revision_number": conversation.get("revision_number", 0)}


@app.post("/api/conversations/{conversation_id}/messages", status_code=202, tags=["research"])
def post_conversation_message(conversation_id: str, payload: ConversationMessageRequest, user: dict = Depends(auth.current_user)):
    from app.conversation_tasks import classify_followup
    database = get_database()
    owner, cid = _oid(user["id"]), _oid(conversation_id)
    conversation = database.conversations.find_one({"_id": cid, "user_id": owner, "deleting": {"$ne": True}})
    if conversation is None:
        raise HTTPException(status_code=404, detail="Resource not found.")
    prior = database.conversation_messages.find_one({"conversation_id": cid, "client_message_id": payload.client_message_id})
    if prior:
        return {"message_id": str(prior["_id"]), "task_id": str(prior["task_id"]) if prior.get("task_id") else None, "status": prior.get("status", "complete"), "duplicate": True}
    latest = database.research_jobs.find_one({"_id": conversation.get("latest_job_id"), "user_id": owner})
    if not latest or not latest.get("paper"):
        raise HTTPException(status_code=409, detail="Wait until the draft is available before sending a follow-up.")
    # A reply to a pending clarification belongs to the existing edit flow,
    # even when the short answer (for example, “Abstract”) has no edit verb.
    if conversation.get("pending_clarification") and (payload.action or "auto").strip().lower()=="auto":
        action = "edit"
    else:
        action = classify_followup(payload.content, payload.action)
    now = datetime.now(timezone.utc)
    message_id = ObjectId()
    if action == "new_topic":
        lock = database.conversations.find_one_and_update(
            {"_id": cid, "user_id": owner, "deleting": {"$ne": True}, "$or": [{"active_action_job_id": None}, {"active_action_job_id": {"$exists": False}}]},
            {"$set": {"active_action_job_id": message_id, "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        if lock is None:
            raise HTTPException(status_code=409, detail="This chat is being removed or is still processing. Refresh and try again.")
        try:
            database.conversation_messages.insert_one({"_id": message_id, "conversation_id": cid, "user_id": owner, "role": "user", "content": payload.content.strip(), "action": action, "status": "complete", "client_message_id": payload.client_message_id, "created_at": now})
            database.conversation_messages.insert_one({"_id": ObjectId(), "conversation_id": cid, "user_id": owner, "role": "assistant", "content": "To research a different topic, select “New research” so this paper and its conversation stay intact.", "action": action, "status": "complete", "created_at": now})
        finally:
            database.conversations.update_one({"_id": cid, "active_action_job_id": message_id}, {"$set": {"active_action_job_id": None, "updated_at": datetime.now(timezone.utc)}})
        return {"message_id": str(message_id), "task_id": None, "status": "complete"}
    task_id = ObjectId()
    locked = database.conversations.find_one_and_update({"_id": cid, "user_id": owner, "deleting": {"$ne": True}, "$or": [{"active_action_job_id": None}, {"active_action_job_id": {"$exists": False}}]}, {"$set": {"active_action_job_id": task_id, "updated_at": now}}, return_document=ReturnDocument.AFTER)
    if locked is None:
        raise HTTPException(status_code=409, detail="PaperPilot is still working on the previous message. Wait for its reply first.")
    try:
        database.conversation_messages.insert_one({"_id": message_id, "conversation_id": cid, "user_id": owner, "role": "user", "content": payload.content.strip(), "action": action, "status": "queued", "client_message_id": payload.client_message_id, "task_id": task_id, "created_at": now})
        database.research_jobs.insert_one({"_id": task_id, "conversation_id": cid, "user_id": owner, "topic": conversation["topic"], "task_type": "conversation_action", "action": action, "message": payload.content.strip(), "message_id": message_id, "parent_job_id": latest["_id"], "base_revision_number": conversation.get("revision_number", 0), "status": "queued", "created_at": now, "updated_at": now})
    except Exception:
        database.conversations.update_one({"_id": cid, "active_action_job_id": task_id}, {"$set": {"active_action_job_id": None}})
        raise
    return {"message_id": str(message_id), "task_id": str(task_id), "status": "queued", "action": action}


@app.get("/api/conversations/{conversation_id}/revisions", tags=["research"])
def list_paper_revisions(conversation_id: str, user: dict = Depends(auth.current_user)):
    database = get_database()
    owner, cid = _oid(user["id"]), _oid(conversation_id)
    if database.conversations.find_one({"_id": cid, "user_id": owner}, {"_id": 1}) is None:
        raise HTTPException(status_code=404, detail="Resource not found.")
    revisions = database.paper_revisions.find({"conversation_id": cid}).sort("revision_number", 1)
    return {"items": [{"id": str(item["_id"]), "revision_number": item["revision_number"], "reason": item.get("reason"), "quality_status": item.get("quality_status"), "changed_sections": item.get("changed_sections", []), "created_at": item["created_at"].isoformat(), "paper": item["paper"]} for item in revisions]}


@app.get("/api/research-jobs/{job_id}", tags=["research"])
def get_job(job_id: str, user: dict = Depends(auth.current_user)):
    database = get_database()
    job = database.research_jobs.find_one({"_id": _oid(job_id), "user_id": _oid(user["id"])})
    if job is None:
        raise HTTPException(status_code=404, detail="Resource not found.")
    return _job_public(job)


@app.post("/api/research-jobs/{job_id}/evidence-decision", tags=["research"])
def decide_evidence(job_id: str, payload: EvidenceDecision, user: dict = Depends(auth.current_user)):
    database = get_database()
    job = database.research_jobs.find_one_and_update(
        {"_id": _oid(job_id), "user_id": _oid(user["id"]), "status": "waiting_for_user"},
        {"$set": {"decision": payload.decision, "updated_at": datetime.now(timezone.utc)}},
        return_document=ReturnDocument.AFTER,
    )
    if job is None:
        raise HTTPException(status_code=409, detail="This run is not waiting for an evidence decision.")
    return _job_public(job)


@app.get("/api/research-jobs/{job_id}/paper", tags=["research"])
def get_paper(job_id: str, user: dict = Depends(auth.current_user)):
    database = get_database()
    job = database.research_jobs.find_one({"_id": _oid(job_id), "user_id": _oid(user["id"])}, {"paper": 1, "quality_status": 1})
    if job is None:
        raise HTTPException(status_code=404, detail="Resource not found.")
    if not job.get("paper"):
        raise HTTPException(status_code=409, detail="The paper is not available yet.")
    quality = job.get("quality_status", "draft_needs_review")
    if quality == "passed" and not paper_is_deliverable(job["paper"]):
        quality = "draft_needs_review"
    return {"paper": job["paper"], "quality_status": quality}


@app.get("/api/research-jobs/{job_id}/docx", tags=["research"])
def download_docx(job_id: str, user: dict = Depends(auth.current_user)):
    database = get_database()
    job = database.research_jobs.find_one({"_id": _oid(job_id), "user_id": _oid(user["id"])}, {"docx_path": 1})
    if job is None or not job.get("docx_path"):
        raise HTTPException(status_code=404, detail="Document not found.")
    path = Path(job["docx_path"]).resolve()
    artifact_root = settings.artifact_dir.resolve()
    if artifact_root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Document not found.")
    return FileResponse(path, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", filename="paperpilot-research-paper.docx")

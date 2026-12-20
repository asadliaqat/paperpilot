"""Small task router for follow-up messages on an existing paper."""

from __future__ import annotations

import re


FOLLOWUP_ACTIONS = {"auto", "question", "edit", "add_evidence", "undo", "new_topic"}


def classify_followup(text: str, requested: str | None = None) -> str:
    """Classify common requests without invoking a model or starting research."""
    action = (requested or "auto").strip().lower()
    if action not in FOLLOWUP_ACTIONS:
        return "auto"
    if action != "auto":
        return action

    value = " ".join(str(text or "").lower().split())
    if re.search(r"\b(new topic|different topic|change (?:the )?topic|start (?:a )?new research)\b", value):
        return "new_topic"
    if re.search(r"\b(undo|revert|go back|restore the previous)\b", value):
        return "undo"
    if re.search(r"\b(shorten|condense|expand|rewrite|revise|rephrase|make .* clearer|make .* shorter|make .* longer|make .* more detailed|add more detail|elaborate|formal|simpler|more concise|change the tone|polish|improve|make .* natural|less generic|less ai[- ]generated)\b", value) or re.search(r"\b(i (?:do not|don't|dont) like|does not sound|doesn't sound|sounds? (?:too )?(?:ai[- ]generated|generic|unnatural|robotic)|looks? (?:so |too )?(?:ai[- ]generated|generic|unnatural|robotic)|reads? (?:too )?(?:ai[- ]generated|generic|unnatural|robotic)|not happy with)\b", value):
        return "edit"
    if re.search(r"\b(add|find|search for|look for)\b.{0,50}\b(new|more|recent|additional|latest)?\s*(studies|sources|evidence|research|papers)\b", value):
        return "add_evidence"
    if value.endswith("?") or re.match(r"^(what|why|how|when|where|who|which|explain|describe)\b", value):
        return "question"
    return "auto"


def session_file_for_job(web_state_dir, job_id) -> str:
    """Return the persisted pipeline session path for a web research job."""
    return str(web_state_dir / str(job_id) / f"web-{job_id}" / "session.json")

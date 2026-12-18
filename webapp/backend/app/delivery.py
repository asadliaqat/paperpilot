"""Paper-delivery invariants and user-safe run notes."""

from __future__ import annotations

import re
from typing import Any


def paper_is_deliverable(paper: Any) -> bool:
    """Return whether a paper has content and internally consistent citations."""
    if not isinstance(paper, dict):
        return False
    if not str(paper.get("title") or "").strip() or not str(paper.get("abstract") or "").strip():
        return False
    sections = paper.get("sections")
    references = paper.get("references")
    if not isinstance(sections, list) or not sections or not isinstance(references, list) or not references:
        return False

    numbers = [ref.get("number") for ref in references if isinstance(ref, dict)]
    if len(numbers) != len(references) or numbers != list(range(1, len(references) + 1)):
        return False
    if any(not str(ref.get("ieee") or "").strip() for ref in references):
        return False
    if any(ref.get("complete") is False for ref in references):
        return False

    valid_numbers = set(numbers)
    used_numbers: set[int] = set()
    factual_count = 0
    for section in sections:
        if not isinstance(section, dict):
            return False
        sentences = section.get("sentences")
        if not isinstance(sentences, list):
            return False
        for sentence in sentences:
            if not isinstance(sentence, dict) or not str(sentence.get("text") or "").strip():
                return False
            if sentence.get("kind") == "connective":
                continue
            factual_count += 1
            citations = sentence.get("citation_numbers")
            if not citations or any(number not in valid_numbers for number in citations):
                return False
            used_numbers.update(citations)
    return factual_count > 0 and used_numbers == valid_numbers


def paper_has_content(paper: Any) -> bool:
    """A reviewable manuscript may be shown even if its references need repair."""
    return (
        isinstance(paper, dict)
        and bool(str(paper.get("title") or "").strip())
        and bool(str(paper.get("abstract") or "").strip())
        and isinstance(paper.get("sections"), list)
        and any(
            any(str(sentence.get("text") or "").strip() for sentence in section["sentences"] if isinstance(sentence, dict))
            for section in paper["sections"]
            if isinstance(section, dict) and isinstance(section.get("sentences"), list)
        )
    )


def user_facing_warnings(warnings: Any) -> list[str]:
    """Collapse provider/LLM diagnostics into short notes safe for the UI."""
    if not isinstance(warnings, (list, tuple)):
        return []
    notes: list[str] = []
    for raw in warnings:
        text = str(raw or "")
        lower = text.lower()
        if "semantic scholar" in lower and ("429" in lower or "rate" in lower):
            note = "One research index temporarily limited requests; results from available indexes were used."
        elif "one or more academic search requests failed" in lower or "openalex:" in lower:
            note = "Some research indexes were temporarily unavailable; results from available indexes were used."
        elif "crossref" in lower or "arxiv metadata" in lower:
            note = "Some publication details could not be confirmed; review the source details in the references."
        elif "abstract" in lower and ("fallback" in lower or "unsupported" in lower or "beyond the claims" in lower):
            note = "The abstract was revised to stay within the retrieved evidence."
        elif "fallback template used" in lower or "writer_fallback" in lower:
            note = "Some sections use a conservative evidence-based draft and may need editorial review."
        elif "stage" in lower and "needs review" in lower:
            note = "A draft was assembled from validated evidence after an automatic writing check needed review."
        elif "draft continues with" in lower or "quality issue" in lower:
            note = "Automated review found items that should be checked before using this draft."
        else:
            # Keep useful plain notes while stripping request URLs and personal contact data.
            note = re.sub(r"https?://\S+", "the provider", text)
            note = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "contact address", note)
            note = re.sub(r"\s+", " ", note).strip()
            note = note[:240]
        if note and note not in notes:
            notes.append(note)
        if len(notes) >= 8:
            break
    return notes


def stage_failure_message(stage: str) -> str:
    if stage == "search":
        return "Academic search services did not return usable sources this time. Please try again or adjust your topic."
    if stage in {"claims", "validate", "gate", "cite"}:
        return "The retrieved evidence could not support a reliable cited draft. Try a more focused topic or run again."
    return "PaperPilot could not finish this research run. Please try again; your saved research history is unchanged."


def user_facing_error(error: Any) -> str | None:
    if not error:
        return None
    text = str(error)
    lower = text.lower()
    match = re.search(r"(?:stopped during|failed during)\s+([a-z_]+)", lower)
    if match:
        return stage_failure_message(match.group(1))
    if "mongo" in lower or "database" in lower:
        return "A temporary database connection issue interrupted this run. Please try again."
    if "unexpected" in lower or "exception" in lower or "traceback" in lower:
        return "PaperPilot could not finish this research run. Please try again."
    if "http://" in lower or "https://" in lower or "@" in text:
        return "PaperPilot could not finish this research run. Please try again."
    return re.sub(r"\s+", " ", text).strip()[:240]

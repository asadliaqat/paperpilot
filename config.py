"""Shared defaults for the AI Research Paper Agent."""
import os
from pathlib import Path


def _load_local_env():
    """Load simple KEY=value entries from the project .env without overriding the shell."""
    env_file = Path(__file__).with_name(".env")
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if name:
            os.environ.setdefault(name, value)


_load_local_env()

SETTINGS = {
    "MODEL_STRONG": "openai/gpt-oss-120b", "MODEL_FAST": "openai/gpt-oss-20b",
    "GROQ_REASONING_EFFORT": "low",
    "MAX_RETRIES": 4, "RETRY_START_SECONDS": 5, "MIN_SECONDS_BETWEEN_CALLS": 2.2,
    "DAILY_TOKEN_LIMIT": 200000, "TOKEN_WARN_FRACTION": .8,
    "CONTACT_EMAIL": os.getenv("CONTACT_EMAIL", ""), "S2_API_KEY": os.getenv("S2_API_KEY", ""),
    "USE_QUERY_EXPANSION": True, "USE_CACHE": True, "ENTAILMENT_AUDIT": True,
    "POOL_PER_PROVIDER": 20, "YEAR_MIN": None, "YEAR_MAX": None,
    "ALLOWED_LANGUAGES": ["en"], "FULL_TEXT_MODE": "auto",
    "MIN_TEXT_CHARS": 300, "MAX_TEXT_CHARS": 6000, "SOURCES_TARGET": 8,
    "SOURCES_MIN": 4, "MAX_PREPRINT_SHARE": .4, "RELEVANCE_MIN": 2,
    "VENUE_BLOCKLIST": [], "CLAIMS_PER_SOURCE_MAX": 6, "CLAIM_MAX_WORDS": 35,
    "QUOTE_MIN_WORDS": 6, "QUOTE_MAX_WORDS": 60, "QUOTE_MATCH_MIN": 90,
    "VALIDATION_BATCH": 8, "MIN_USABLE_CLAIMS": 12, "PAPER_TARGET_WORDS": 2000,
    "SECTION_MIN_WORDS": 120, "SECTION_MAX_WORDS": 450, "WORD_TOLERANCE": .25,
    "ABSTRACT_WORDS": (120, 180), "SECTION_NUMBERING": "arabic", "AUTHOR_LINE": "",
    "CHAT_CONTEXT_MESSAGES": 6, "EDIT_LOG_LINES": 8, "MAX_VERSIONS_PER_SECTION": 10,
    "ALLOW_LIMITED": False, "STATE_DIR": os.getenv("AGENT_STATE_DIR", "agent_state"),
}

# Backward-compatible names used by the original demo.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = SETTINGS["MODEL_STRONG"]
GROQ_FALLBACK_MODELS = [SETTINGS["MODEL_FAST"]]
OPENALEX_BASE_URL = "https://api.openalex.org/works"
SEMANTIC_SCHOLAR_BASE_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
MAX_SOURCES_PER_SEARCH = SETTINGS["SOURCES_TARGET"]
SEARCH_POOL_SIZE = SETTINGS["POOL_PER_PROVIDER"]
CONTACT_EMAIL = SETTINGS["CONTACT_EMAIL"]

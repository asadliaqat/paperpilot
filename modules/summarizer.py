"""
Summarizer module - Functionality 2

Takes a Source (with its raw_text already filled in by the Search
module) and returns a short summary of its key points, focused on the
original research topic.

Uses Groq's free API, serving openai/gpt-oss-120b, a genuinely
open-weight model (OpenAI's own open-source release), not a closed
proprietary one. Free, no card required: https://console.groq.com/keys

Includes automatic retry with backoff: free tiers occasionally return
a 429 (rate limited) or a 5xx (server busy) that has nothing to do
with our code. Instead of crashing the whole run, we wait a bit and
try again, and if the primary model stays unavailable, we fall back
to a second model before giving up on that one source.
"""

import time
import groq
from groq import Groq
from config import GROQ_API_KEY, GROQ_MODEL, GROQ_FALLBACK_MODELS

client = Groq(api_key=GROQ_API_KEY)

MAX_RETRIES = 4
INITIAL_WAIT_SECONDS = 5  # doubles each retry: 5s, 10s, 20s, 40s

# Try the primary model first, then each fallback in order
MODELS_TO_TRY = [GROQ_MODEL] + GROQ_FALLBACK_MODELS

SUMMARY_PROMPT = """You are helping build a research paper. Summarize the key points \
of the following source, focused only on how it relates to the topic below.

Rules:
- Only use information present in the source text. Do not add outside facts.
- Keep it to 3-4 short bullet points.
- If the source text is empty or too thin to summarize, say so plainly \
instead of making something up.

Topic: {topic}

Source title: {title}
Source text: {raw_text}
"""


def _is_retryable(error) -> bool:
    """429 (rate limited) and 5xx (server busy) are worth retrying.
    Anything else (bad key, bad request) is not."""
    if isinstance(error, groq.RateLimitError):
        return True
    if isinstance(error, groq.APIStatusError) and error.status_code >= 500:
        return True
    return False


def _generate_with_retry(prompt: str) -> str:
    """
    Call Groq, retrying with increasing wait times on rate limits or
    server errors. If a model stays unavailable through all its
    retries, move on to the next model in MODELS_TO_TRY. Any other
    kind of error (bad API key, invalid request) is raised immediately
    since retrying won't fix those.
    """
    last_error = None

    for model_index, model_name in enumerate(MODELS_TO_TRY):
        wait_seconds = INITIAL_WAIT_SECONDS
        is_last_model = model_index == len(MODELS_TO_TRY) - 1

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = client.chat.completions.create(
                    model=model_name,
                    messages=[{"role": "user", "content": prompt}],
                )
                return response.choices[0].message.content
            except (groq.RateLimitError, groq.APIStatusError) as e:
                last_error = e
                if not _is_retryable(e):
                    raise  # a real client error, don't retry

                if attempt < MAX_RETRIES:
                    print(
                        f"  {model_name} busy/rate-limited "
                        f"(attempt {attempt}/{MAX_RETRIES}). Waiting {wait_seconds}s..."
                    )
                    time.sleep(wait_seconds)
                    wait_seconds *= 2
                elif not is_last_model:
                    print(f"  {model_name} still unavailable, switching to {MODELS_TO_TRY[model_index + 1]}...")

    # every model, every retry, all exhausted
    raise last_error


def summarize_source(source: dict, topic: str) -> dict:
    """
    Given a Source dict and the overall research topic, return a
    Summary dict: { source_id, title, summary_text }.
    """
    if not source.get("raw_text"):
        return {
            "source_id": source.get("id"),
            "title": source.get("title"),
            "summary_text": "(No text available for this source, skipped.)",
        }

    prompt = SUMMARY_PROMPT.format(
        topic=topic,
        title=source.get("title", ""),
        raw_text=source.get("raw_text", ""),
    )

    try:
        summary_text = _generate_with_retry(prompt).strip()
    except (groq.RateLimitError, groq.APIStatusError):
        # Every model we tried stayed unavailable through all retries.
        # Don't crash the whole run over one source, mark it honestly instead.
        summary_text = "(Summary unavailable: all models were busy after several retries.)"

    return {
        "source_id": source.get("id"),
        "title": source.get("title"),
        "summary_text": summary_text,
    }


def summarize_all(sources: list, topic: str) -> list:
    """Summarize a list of Source dicts. Returns a list of Summary dicts."""
    return [summarize_source(s, topic) for s in sources]


if __name__ == "__main__":
    # quick manual test (requires GROQ_API_KEY to be set)
    from search import search_sources

    topic = "large language model hallucination detection"
    sources = search_sources(topic, max_results=2)
    summaries = summarize_all(sources, topic)

    for s in summaries:
        print(f"\n{s['title']}")
        print(s["summary_text"])

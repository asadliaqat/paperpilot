"""
Extractor module

OpenAlex and Semantic Scholar often have a paper's metadata (title,
authors, year) but not its abstract, publishers frequently don't share
abstract text due to licensing. When that happens, this module tries
to pull real text directly from the paper's open-access page instead
of leaving the source empty.

If extraction fails or no open-access link exists, it returns "" and
the source is simply treated as unusable, never faked.
"""

import trafilatura


def fetch_full_text(url: str) -> str:
    """
    Try to pull clean, readable text from a URL (an open-access paper
    page or PDF landing page). Returns "" if it fails for any reason.
    """
    if not url:
        return ""

    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return ""

        text = trafilatura.extract(downloaded)
        return text or ""
    except Exception:
        # Extraction can fail for many reasons (paywall, timeout, weird
        # PDF encoding). We don't want one bad URL to crash the pipeline.
        return ""


if __name__ == "__main__":
    # quick manual test
    test_url = "https://en.wikipedia.org/wiki/Large_language_model"
    text = fetch_full_text(test_url)
    print(f"Extracted {len(text)} characters.")
    print(text[:300])

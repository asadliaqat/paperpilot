"""
Search module - Functionality 1 (improved)

Problem this solves: OpenAlex often has a paper's metadata but not its
abstract (publisher licensing restrictions), which meant many sources
came back empty and got skipped downstream. This version:

  1. Pulls a wider pool of candidates (not just the first 5)
  2. Tries the abstract first, then falls back to fetching the actual
     open-access full text when no abstract is available
  3. If OpenAlex still can't fill enough usable sources, backfills the
     gap from Semantic Scholar
  4. Only returns sources that actually have usable text, never a
     source with raw_text = "" that would silently break later stages

Matches the "Source" data model from the PRD:
    id, title, authors, year, url, doi, type, raw_text, credibility_score
"""

import requests
from config import (
    OPENALEX_BASE_URL,
    SEMANTIC_SCHOLAR_BASE_URL,
    MAX_SOURCES_PER_SEARCH,
    SEARCH_POOL_SIZE,
    CONTACT_EMAIL,
)
from modules.extractor import fetch_full_text


# ---------- OpenAlex ----------

def _rebuild_abstract(inverted_index):
    """OpenAlex stores abstracts as {word: [positions]}. Rebuild plain text."""
    if not inverted_index:
        return ""

    max_pos = max(pos for positions in inverted_index.values() for pos in positions)
    words = [""] * (max_pos + 1)
    for word, positions in inverted_index.items():
        for pos in positions:
            words[pos] = word

    return " ".join(words)


def _openalex_to_source(work):
    authors = [
        a["author"]["display_name"]
        for a in work.get("authorships", [])
        if a.get("author")
    ]
    work_type = "peer-reviewed" if work.get("type") == "article" else "preprint"
    oa_url = (work.get("open_access") or {}).get("oa_url")
    landing_url = (work.get("primary_location") or {}).get("landing_page_url")

    return {
        "id": work.get("id"),
        "title": work.get("display_name"),
        "authors": authors,
        "year": work.get("publication_year"),
        "url": landing_url or oa_url or work.get("id"),
        "oa_url": oa_url,  # kept separately so we know where to try full-text extraction
        "doi": work.get("doi"),
        "type": work_type,
        "raw_text": _rebuild_abstract(work.get("abstract_inverted_index")),
        "credibility_score": None,
        "provider": "openalex",
    }


def _search_openalex_pool(topic: str, pool_size: int) -> list:
    params = {"search": topic, "per-page": pool_size, "mailto": CONTACT_EMAIL}
    response = requests.get(OPENALEX_BASE_URL, params=params, timeout=15)
    response.raise_for_status()
    results = response.json().get("results", [])
    return [_openalex_to_source(w) for w in results]


# ---------- Semantic Scholar (backfill) ----------

def _semantic_scholar_to_source(paper):
    authors = [a.get("name") for a in paper.get("authors", []) if a.get("name")]
    pub_types = paper.get("publicationTypes") or []
    work_type = "peer-reviewed" if "JournalArticle" in pub_types else "preprint"
    oa_pdf = (paper.get("openAccessPdf") or {}).get("url")
    doi = (paper.get("externalIds") or {}).get("DOI")

    return {
        "id": paper.get("paperId"),
        "title": paper.get("title"),
        "authors": authors,
        "year": paper.get("year"),
        "url": paper.get("url") or oa_pdf,
        "oa_url": oa_pdf,
        "doi": f"https://doi.org/{doi}" if doi else None,
        "type": work_type,
        "raw_text": paper.get("abstract") or "",
        "credibility_score": None,
        "provider": "semantic_scholar",
    }


def _search_semantic_scholar_pool(topic: str, pool_size: int) -> list:
    params = {
        "query": topic,
        "limit": pool_size,
        "fields": "title,abstract,authors,year,externalIds,openAccessPdf,url,publicationTypes",
    }
    response = requests.get(SEMANTIC_SCHOLAR_BASE_URL, params=params, timeout=15)
    response.raise_for_status()
    results = response.json().get("data", [])
    return [_semantic_scholar_to_source(p) for p in results]


# ---------- Shared: fill missing text, then filter to usable sources ----------

def _fill_missing_text(sources: list) -> list:
    """For any source with no abstract, try pulling real full text from its
    open-access URL. Leaves raw_text as "" if that also fails."""
    for s in sources:
        if not s["raw_text"] and s.get("oa_url"):
            s["raw_text"] = fetch_full_text(s["oa_url"])
    return sources


def _dedupe(sources: list) -> list:
    """Remove sources that are clearly the same paper (same title, case-insensitive)."""
    seen_titles = set()
    unique = []
    for s in sources:
        key = (s.get("title") or "").strip().lower()
        if key and key not in seen_titles:
            seen_titles.add(key)
            unique.append(s)
    return unique


def search_sources(topic: str, max_results: int = MAX_SOURCES_PER_SEARCH,
                    pool_size: int = SEARCH_POOL_SIZE) -> list:
    """
    Search for real, usable sources on `topic`.

    Strategy:
      1. Pull a wide pool from OpenAlex, fill missing abstracts via
         full-text extraction, keep only sources with usable text.
      2. If that's not enough to reach max_results, backfill from
         Semantic Scholar the same way.
      3. Return up to max_results usable sources (never empty ones).
    """
    # Step 1: OpenAlex
    openalex_pool = _search_openalex_pool(topic, pool_size)
    openalex_pool = _fill_missing_text(openalex_pool)
    usable = [s for s in openalex_pool if s["raw_text"]]

    # Step 2: backfill from Semantic Scholar if needed
    if len(usable) < max_results:
        try:
            ss_pool = _search_semantic_scholar_pool(topic, pool_size)
            ss_pool = _fill_missing_text(ss_pool)
            ss_usable = [s for s in ss_pool if s["raw_text"]]
            usable = _dedupe(usable + ss_usable)
        except requests.RequestException:
            # Semantic Scholar being unavailable shouldn't break the whole search,
            # we just work with what OpenAlex gave us.
            pass

    final_sources = usable[:max_results]

    # Clean up the helper fields before returning (not part of the PRD's Source model)
    for s in final_sources:
        s.pop("oa_url", None)
        s.pop("provider", None)

    if len(final_sources) < max_results:
        print(
            f"Note: only found {len(final_sources)} usable sources "
            f"(with real text) out of {max_results} requested for this topic."
        )

    return final_sources


if __name__ == "__main__":
    topic = "renewable energy adoption in developing countries"
    sources = search_sources(topic)
    print(f"\nFound {len(sources)} usable sources:\n")
    for s in sources:
        print(f"- {s['title']} ({s['year']}) [{s['type']}]")
        print(f"  text length: {len(s['raw_text'])} characters")

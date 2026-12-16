"""Zero-cost factual web research using Wikipedia REST & MediaWiki Search APIs."""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote

import requests

from studio.models import ResearchSource

HEADERS = {
    "User-Agent": "AI-Shorts-Studio/1.0 (Local Fact Verification; Python requests)",
    "Accept": "application/json",
}


def fetch_wikipedia_summary(page_title: str, timeout: float = 8.0) -> ResearchSource | None:
    """Fetch canonical Wikipedia summary and verified URL via public REST API."""
    slug = quote(page_title.replace(" ", "_"), safe="")
    api_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    try:
        resp = requests.get(api_url, headers=HEADERS, timeout=timeout)
        if resp.status_code != 200:
            return None
        data = resp.json()
        extract = (data.get("extract") or "").strip()
        if len(extract) < 25:
            return None
        canonical_url = (
            data.get("content_urls", {}).get("desktop", {}).get("page")
            or f"https://en.wikipedia.org/wiki/{slug}"
        )
        return ResearchSource(
            title=data.get("title") or page_title,
            url=canonical_url,
            publisher="Wikipedia (REST API v1)",
            summary=extract[:600],
            verified=True,
            http_status=resp.status_code,
            fetched_at=datetime.now(timezone.utc).isoformat(),
        )
    except Exception:
        return None


def search_wikipedia_topics(query: str, limit: int = 5, timeout: float = 8.0) -> list[str]:
    """Discover factual Wikipedia article titles for a query."""
    try:
        resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": limit,
                "format": "json",
            },
            headers=HEADERS,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return []
        hits = resp.json().get("query", {}).get("search", [])
        return [h["title"] for h in hits if h.get("title")]
    except Exception:
        return []


def verify_source_url(url: str, timeout: float = 6.0) -> tuple[bool, int | None]:
    """Verify an https:// reference URL responds cleanly."""
    if not url.startswith("https://"):
        return False, None
    try:
        resp = requests.head(url, headers=HEADERS, allow_redirects=True, timeout=timeout)
        if resp.status_code >= 400:
            resp = requests.get(url, headers=HEADERS, allow_redirects=True, timeout=timeout, stream=True)
        return (200 <= resp.status_code < 400), resp.status_code
    except Exception:
        return False, None


def research_topic(
    wiki_titles: list[str],
    fallback_url: str,
    fallback_title: str,
    fallback_summary: str,
    secondary_url: str | None = None,
    require_live: bool = False,
) -> tuple[list[ResearchSource], list[str]]:
    """Gather verified factual sources & extract key bullet notes for a concept."""
    sources: list[ResearchSource] = []
    notes: list[str] = []

    for title in wiki_titles:
        src = fetch_wikipedia_summary(title)
        if src:
            sources.append(src)
            # Split summary into crisp factual sentences
            for sent in src.summary.split(". "):
                clean = sent.strip().rstrip(".")
                if len(clean) >= 24:
                    notes.append(clean + ".")
            break

    if secondary_url:
        ok, code = verify_source_url(secondary_url)
        if ok:
            sources.append(
                ResearchSource(
                    title=f"{fallback_title} — Reference",
                    url=secondary_url,
                    publisher="Verified External Reference",
                    summary=fallback_summary,
                    verified=True,
                    http_status=code,
                    fetched_at=datetime.now(timezone.utc).isoformat(),
                )
            )

    if not sources:
        if require_live:
            raise RuntimeError(f"Live research verification failed for {wiki_titles}")
        sources.append(
            ResearchSource(
                title=fallback_title,
                url=fallback_url,
                publisher="Curated Encyclopedic Reference (offline fallback)",
                summary=fallback_summary,
                verified=False,
                http_status=None,
                fetched_at=datetime.now(timezone.utc).isoformat(),
            )
        )
        notes.append(fallback_summary)

    if len(notes) < 2:
        notes.append(fallback_summary)

    return sources, notes[:5]

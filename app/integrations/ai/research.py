import asyncio
import re
from datetime import date

import httpx

from app.core.api_keys import get_api_key

MAX_OFFICIAL_RESULTS = 4
MAX_GENERAL_RESULTS = 5
MAX_QUERY_CHARS = 380  # Tavily rejects queries over 400 characters.
SEARCH_ATTEMPTS = 2

DOMAIN_PATTERN = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
# Anyone can publish on these, so a page there is never official just by its domain.
SHARED_HOSTS = {
    "github.com", "github.io", "gitlab.com", "medium.com", "substack.com", "linkedin.com",
    "youtube.com", "x.com", "twitter.com", "reddit.com", "facebook.com", "wikipedia.org",
    "en.wikipedia.org", "dev.to", "wordpress.com", "blogspot.com", "stackoverflow.com",
}


class ResearchError(Exception):
    pass


async def search_web(
    query: str,
    official_domains: list[str] | None = None,
    not_before: date | None = None,
    max_general: int = MAX_GENERAL_RESULTS,
) -> list[dict]:
    """Search the web via Tavily, listing pages from `official_domains` first.

    Returns a list of {"title", "url", "content", "full_text", "official"} dicts.
    """
    if not get_api_key("tavily"):
        raise ResearchError("TAVILY_API_KEY is not configured")

    domains = clean_domains(official_domains or [])
    searches = [_search(query, max_general, not_before)]
    if domains:
        searches.append(_search(query, MAX_OFFICIAL_RESULTS, not_before, domains))
    general, *official = await asyncio.gather(*searches)

    found = (official[0] if official else []) + general
    return merge_sources([{**s, "official": _is_on(s["url"], domains)} for s in found])


def merge_sources(found: list[dict]) -> list[dict]:
    """Drop repeated pages and put official ones first."""
    sources: list[dict] = []
    seen: set[str] = set()
    for item in found:
        keys = {_url_key(item["url"]), item["full_text"] or item["content"]}
        if seen & keys:
            continue
        seen |= keys
        sources.append(item)
    return sorted(sources, key=lambda s: not s["official"])


def clean_domains(domains: list) -> list[str]:
    cleaned = [d.strip().lower().removeprefix("www.") for d in domains if isinstance(d, str)]
    return [d for d in cleaned if DOMAIN_PATTERN.match(d) and d not in SHARED_HOSTS][:8]


def _is_on(url: str, domains: list[str]) -> bool:
    host = (httpx.URL(url).host or "").lower()
    return any(host == d or host.endswith(f".{d}") for d in domains)


def _url_key(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url.split("#")[0]).rstrip("/").lower()


async def _search(
    query: str, max_results: int, not_before: date | None, domains: list[str] | None = None
) -> list[dict]:
    payload = {
        "api_key": get_api_key("tavily"),
        "query": query[:MAX_QUERY_CHARS],
        "search_depth": "advanced",
        "max_results": max_results,
        "include_answer": False,
        "include_raw_content": True,
    }
    if domains:
        payload["include_domains"] = domains
    if not_before:
        payload["start_date"] = not_before.isoformat()

    async with httpx.AsyncClient(timeout=30) as client:
        for attempt in range(SEARCH_ATTEMPTS):
            try:
                response = await client.post("https://api.tavily.com/search", json=payload)
                response.raise_for_status()
                break
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                if attempt == SEARCH_ATTEMPTS - 1:
                    raise ResearchError(f"Web search failed ({type(exc).__name__})") from exc
                await asyncio.sleep(2)
        data = response.json()

    return [
        {
            "title": item.get("title") or "",
            "url": item["url"],
            "content": item.get("content") or "",
            "full_text": item.get("raw_content") or "",
        }
        for item in data.get("results", [])
        if item.get("url")
    ]

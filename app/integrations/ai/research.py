import asyncio
import logging

import httpx

from app.core.config import settings
from app.integrations.ai.llm_client import suggest_official_domains

logger = logging.getLogger(__name__)

MAX_OFFICIAL_RESULTS = 4
MAX_GENERAL_RESULTS = 5


class ResearchError(Exception):
    pass


async def research_topic(query: str) -> list[dict]:
    """Search the web via Tavily, listing official and primary sources first.

    Returns a list of {"title", "url", "content", "full_text", "published_date",
    "official"} dicts.
    """
    if not settings.TAVILY_API_KEY:
        raise ResearchError("TAVILY_API_KEY is not configured")

    general, official = await asyncio.gather(
        _search(query, MAX_GENERAL_RESULTS), _search_official(query)
    )

    sources: dict[str, dict] = {}
    for source in official + general:
        sources.setdefault(source["url"].split("#")[0].rstrip("/"), source)
    return list(sources.values())


async def _search_official(query: str) -> list[dict]:
    # A bonus on top of the general search, so a failure here must not block the post.
    try:
        domains = await suggest_official_domains(query)
        if not domains:
            return []
        results = await _search(query, MAX_OFFICIAL_RESULTS, domains)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Official-source search failed: %s", type(exc).__name__)
        return []
    return [{**source, "official": True} for source in results]


async def _search(query: str, max_results: int, domains: list[str] | None = None) -> list[dict]:
    payload = {
        "api_key": settings.TAVILY_API_KEY,
        "query": query,
        "search_depth": "advanced",
        "max_results": max_results,
        "include_answer": False,
        "include_raw_content": True,
    }
    if domains:
        payload["include_domains"] = domains

    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.post("https://api.tavily.com/search", json=payload)
        response.raise_for_status()
        data = response.json()

    return [
        {
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "content": item.get("content") or "",
            "full_text": item.get("raw_content") or "",
            "published_date": item.get("published_date") or "",
            "official": False,
        }
        for item in data.get("results", [])
        if item.get("url")
    ]

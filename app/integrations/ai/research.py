import httpx

from app.core.config import settings


class ResearchError(Exception):
    pass


async def research_topic(query: str, max_results: int = 5) -> list[dict]:
    """Search the web for real, current sources about `query` via Tavily.

    Returns a list of {"title": str, "url": str, "content": str} dicts.
    """
    if not settings.TAVILY_API_KEY:
        raise ResearchError("TAVILY_API_KEY is not configured")

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": settings.TAVILY_API_KEY,
                "query": query,
                "search_depth": "basic",
                "max_results": max_results,
                "include_answer": False,
            },
        )
        response.raise_for_status()
        data = response.json()

    results = data.get("results", [])
    return [
        {
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "content": item.get("content", ""),
        }
        for item in results
        if item.get("url")
    ]

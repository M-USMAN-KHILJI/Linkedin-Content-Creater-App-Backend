from unittest.mock import AsyncMock

import httpx
import pytest

from app.integrations.ai import llm_client, research

SOURCES = [
    {"title": "A", "url": "https://a.com", "content": "Team **A** scored 91.25%, up from [24%](https://x.y)."},
    {"title": "B", "url": "https://b.com", "content": "The study is now outdated."},
]
DRAFT = {"post_text": "Post", "hashtags": ["#AI"], "image_prompt": "Lab"}


def claim(quote, verdict="supported"):
    return {"claim": "c", "quote": quote, "verdict": verdict}


@pytest.mark.parametrize(
    "quote", ["Team A scored 91.25%", "team A scored ... up from 24%", "The study is now outdated."]
)
def test_real_quotes_are_accepted(quote):
    assert llm_client.find_unproven_claims([claim(quote)], SOURCES) == []


@pytest.mark.parametrize(
    "item",
    [
        claim("Team A scored 97%"),
        claim(None),
        claim("..."),
        claim("Team A scored ... now outdated"),
        claim("Team A scored 91.25%", "unsupported"),
    ],
)
def test_unproven_claims_are_caught(item):
    assert llm_client.find_unproven_claims([item], SOURCES) == ["c"]


async def test_unproven_claims_trigger_a_removal_pass(monkeypatch):
    call = AsyncMock(
        side_effect=[{**DRAFT, "claims": [claim("made up")]}, {**DRAFT, "post_text": "Fixed"}]
    )
    monkeypatch.setattr(llm_client, "_call_gemini", call)
    assert (await llm_client.fact_check_draft(DRAFT, SOURCES))["post_text"] == "Fixed"


async def test_fact_check_without_claims_fails(monkeypatch):
    monkeypatch.setattr(llm_client, "_call_gemini", AsyncMock(return_value=DRAFT))
    with pytest.raises(llm_client.LLMError):
        await llm_client.fact_check_draft(DRAFT, SOURCES)


@pytest.mark.parametrize("failure", [429, httpx.ReadTimeout("slow")])
async def test_errors_are_retried_and_never_contain_the_key(monkeypatch, failure):
    requests = []

    def handler(request):
        requests.append(request)
        if isinstance(failure, Exception):
            raise failure
        return httpx.Response(failure)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        llm_client.httpx,
        "AsyncClient",
        lambda **_: real_client(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(llm_client.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(llm_client.settings, "GEMINI_API_KEY", "top-secret")
    with pytest.raises(llm_client.LLMError) as error:
        await llm_client.generate_post_draft("prompt")
    assert len(requests) == 3
    assert "top-secret" not in str(error.value) + str(requests[0].url)


async def test_official_sources_come_first_without_duplicates(monkeypatch):
    async def search(_query, _limit, domains=None):
        urls = ["https://o.org/x"] if domains else ["https://blog.com", "https://o.org/x/"]
        return [{"url": u, "official": False} for u in urls]

    monkeypatch.setattr(research, "_search", search)
    monkeypatch.setattr(research.settings, "TAVILY_API_KEY", "k")
    monkeypatch.setattr(research, "suggest_official_domains", AsyncMock(return_value=["o.org"]))
    found = await research.research_topic("topic")
    assert [(s["url"], s["official"]) for s in found] == [
        ("https://o.org/x", True),
        ("https://blog.com", False),
    ]

    monkeypatch.setattr(
        research, "suggest_official_domains", AsyncMock(side_effect=RuntimeError("down"))
    )
    assert len(await research.research_topic("topic")) == 2

from unittest.mock import AsyncMock

import httpx
import pytest

from app.integrations.ai import llm_client


@pytest.mark.parametrize("failure", [429, 200, httpx.ReadTimeout("slow")])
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
        await llm_client.call_gemini("prompt")
    assert len(requests) == 4
    assert "top-secret" not in str(error.value) + str(requests[0].url)

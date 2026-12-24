import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.integrations.ai import llm_client


@pytest.fixture
def gemini(monkeypatch):
    """Answer each request with `behaviour[model]`: a status, an exception or a delay in seconds."""
    used = []

    def _gemini(**behaviour):
        async def handler(request):
            model = str(request.url).split("models/")[1].split(":")[0]
            used.append((model, str(request.url)))
            result = behaviour[model]
            if isinstance(result, Exception):
                raise result
            if isinstance(result, float):
                await real_sleep(result)
                result = "ok"
            if result != "ok":
                return httpx.Response(result)
            text = json.dumps({"from": model})
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]}
            )

        real_sleep, real_client = asyncio.sleep, httpx.AsyncClient
        monkeypatch.setattr(
            llm_client.httpx,
            "AsyncClient",
            lambda **_: real_client(transport=httpx.MockTransport(handler)),
        )
        monkeypatch.setattr(llm_client.asyncio, "sleep", AsyncMock())
        monkeypatch.setattr(llm_client, "BACKUP_AFTER_SECONDS", 0.05)
        monkeypatch.setattr(llm_client.settings, "GEMINI_API_KEY", "top-secret")
        monkeypatch.setattr(llm_client.settings, "GEMINI_TEXT_MODEL", "main")
        monkeypatch.setattr(llm_client.settings, "GEMINI_BACKUP_MODEL", "backup")
        return used

    return _gemini


@pytest.mark.parametrize("failure", [429, 200, httpx.ReadTimeout("slow")])
async def test_errors_are_retried_and_never_contain_the_key(gemini, failure):
    used = gemini(main=failure, backup=failure)
    with pytest.raises(llm_client.LLMError) as error:
        await llm_client.call_gemini("prompt")
    assert [model for model, _ in used] == ["main", "backup"] * 3
    assert "top-secret" not in str(error.value) + str(used)


async def test_only_the_main_model_is_used_when_it_answers(gemini):
    used = gemini(main="ok", backup="ok")
    assert await llm_client.call_gemini("prompt") == {"from": "main"}
    assert len(used) == 1


@pytest.mark.parametrize("trouble", [503, 5.0])
async def test_backup_answers_when_the_main_model_is_busy_or_hangs(gemini, trouble):
    gemini(main=trouble, backup="ok")
    assert await llm_client.call_gemini("prompt") == {"from": "backup"}


async def test_slow_main_answer_still_counts_when_the_backup_fails(gemini):
    gemini(main=0.15, backup=404)
    assert await llm_client.call_gemini("prompt") == {"from": "main"}


async def test_a_rejected_key_is_not_retried(gemini):
    used = gemini(main=403, backup="ok")
    with pytest.raises(llm_client.LLMError):
        await llm_client.call_gemini("prompt")
    assert len(used) == 1

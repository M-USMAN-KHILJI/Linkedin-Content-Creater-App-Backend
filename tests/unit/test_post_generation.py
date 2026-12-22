import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.integrations.ai.prompts import build_draft_prompt, build_fact_check_prompt
from app.modules.content import service

SOURCE = {
    "title": "Official results",
    "url": "https://example.com",
    "content": "Team A scored 91%.",
    "full_text": "x" * 1000 + " LATE CAVEAT",
    "published_date": "2026-12-04",
}
DRAFT = {"post_text": "Team A scored 99%.", "hashtags": ["#AI"], "image_prompt": "A lab"}


def test_prompts_include_late_source_text_and_date():
    for prompt in (
        build_draft_prompt("AI topic", [SOURCE]),
        build_fact_check_prompt(DRAFT, [SOURCE]),
    ):
        assert "LATE CAVEAT" in prompt
        assert "2026-12-04" in prompt


@pytest.fixture
def pipeline(monkeypatch):
    mocks = SimpleNamespace(
        research=AsyncMock(return_value=[SOURCE]),
        draft=AsyncMock(return_value=DRAFT),
        check=AsyncMock(return_value={**DRAFT, "post_text": "Team A scored 91%."}),
        image=AsyncMock(return_value=b"img"),
        create=AsyncMock(side_effect=lambda _db, post: post),
    )
    monkeypatch.setattr(service, "research_topic", mocks.research)
    monkeypatch.setattr(service, "generate_post_draft", mocks.draft)
    monkeypatch.setattr(service, "fact_check_draft", mocks.check)
    monkeypatch.setattr(service, "generate_post_image", mocks.image)
    monkeypatch.setattr(service, "notify", AsyncMock())
    monkeypatch.setattr(service.content_repo, "list_by_user", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.content_repo, "create_post", mocks.create)
    monkeypatch.setattr(
        service, "get_storage_backend", lambda: SimpleNamespace(save=AsyncMock(return_value="/i"))
    )
    monkeypatch.setattr(service, "_to_post_out", lambda post, _url: post)
    return mocks


USER = SimpleNamespace(id=uuid.uuid4())


async def test_saves_the_fact_checked_text(pipeline):
    post = await service.generate_post(None, USER, "AI topic")
    assert post.post_text == "Team A scored 91%."
    assert "full_text" not in post.sources[0]


async def test_no_sources_stops_before_drafting(pipeline):
    pipeline.research.return_value = []
    with pytest.raises(service.NoSourcesFoundError):
        await service.generate_post(None, USER, "AI topic")
    pipeline.draft.assert_not_awaited()


async def test_failed_fact_check_never_saves_a_post(pipeline):
    pipeline.check.side_effect = RuntimeError("down")
    with pytest.raises(service.PostGenerationError):
        await service.generate_post(None, USER, "AI topic")
    pipeline.create.assert_not_awaited()

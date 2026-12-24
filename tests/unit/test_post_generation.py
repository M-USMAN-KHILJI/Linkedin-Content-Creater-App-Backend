import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.content import service

DRAFT = {
    "post_text": "Team A scored 91%.",
    "hashtags": ["#AI"],
    "image_prompt": "A lab",
    "sources": [{"title": "Official", "url": "https://example.com", "content": "quote"}],
}
USER = SimpleNamespace(id=uuid.uuid4())


@pytest.fixture
def mocks(monkeypatch):
    mocks = SimpleNamespace(
        draft=AsyncMock(return_value=DRAFT),
        image=AsyncMock(return_value=b"img"),
        create=AsyncMock(side_effect=lambda _db, post: post),
        notify=AsyncMock(),
    )
    monkeypatch.setattr(service, "load_saved_keys", AsyncMock())
    monkeypatch.setattr(service, "create_draft", mocks.draft)
    monkeypatch.setattr(service, "generate_post_image", mocks.image)
    monkeypatch.setattr(service, "notify", mocks.notify)
    monkeypatch.setattr(service.content_repo, "list_by_user", AsyncMock(return_value=[]))
    monkeypatch.setattr(service.content_repo, "create_post", mocks.create)
    monkeypatch.setattr(
        service, "get_storage_backend", lambda: SimpleNamespace(save=AsyncMock(return_value="/i"))
    )
    return mocks


async def test_saves_the_reviewed_draft_and_its_sources(mocks, monkeypatch):
    monkeypatch.setattr(service, "_to_post_out", lambda post, _url: post)
    post = await service.generate_post(None, USER, "AI topic")
    assert post.post_text == DRAFT["post_text"]
    assert post.sources == DRAFT["sources"]


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (service.NotEnoughEvidenceError("Try a more specific topic."), service.NotEnoughSourcesError),
        (RuntimeError("down"), service.PostGenerationError),
    ],
)
async def test_unverified_post_is_never_illustrated_or_saved(mocks, failure, expected):
    mocks.draft.side_effect = failure
    with pytest.raises(expected):
        await service.generate_post(None, USER, "AI topic")
    mocks.image.assert_not_awaited()
    mocks.create.assert_not_awaited()
    mocks.notify.assert_awaited_once()

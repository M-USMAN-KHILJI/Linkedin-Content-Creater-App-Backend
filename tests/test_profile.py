import base64

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.security import create_access_token, hash_password
from app.integrations.storage.local import LocalStorageBackend
from app.modules.notifications import service as notifications_service
from app.modules.users import repository as user_repository
from app.modules.users import service as users_service
from app.shared.enums import NotificationType

PASSWORD = "Password123"
JPEG = base64.b64encode(b"\xff\xd8\xff" + b"0" * 20).decode()


@pytest_asyncio.fixture
async def signed_in(client, db_engine, tmp_path, monkeypatch):
    """A signed-in user, with photos saved to a temporary folder."""
    monkeypatch.setattr(
        users_service, "get_storage_backend", lambda: LocalStorageBackend(str(tmp_path))
    )
    async with async_sessionmaker(bind=db_engine, expire_on_commit=False)() as db:
        user = await user_repository.create_user(db, "Alex", "a@example.com", hash_password(PASSWORD))
        user.is_active = True
        await db.commit()
    client.headers["Authorization"] = f"Bearer {create_access_token(str(user.id))}"
    return client, user.id, tmp_path


async def test_profile_needs_sign_in(client):
    assert (await client.get("/api/v1/users/me")).status_code == 401
    response = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "NewPassword1"},
    )
    assert response.status_code == 401


async def test_name_and_photo_are_saved(signed_in):
    client, user_id, folder = signed_in
    response = await client.patch("/api/v1/users/me", json={"name": " Sam ", "photo_base64": JPEG})
    assert response.status_code == 200

    profile = (await client.get("/api/v1/users/me")).json()
    assert profile["name"] == "Sam"
    assert profile["avatar_url"].startswith(f"/media/avatars/{user_id}.jpg?v=")
    assert (folder / "avatars" / f"{user_id}.jpg").exists()

    await client.patch("/api/v1/users/me", json={"remove_photo": True})
    profile = (await client.get("/api/v1/users/me")).json()
    assert (profile["name"], profile["avatar_url"]) == ("Sam", None)


@pytest.mark.parametrize(
    "body", [{"name": "  "}, {"photo_base64": "not base64!"}, {"photo_base64": "aGVsbG8="}]
)
async def test_bad_profile_data_is_rejected(signed_in, body):
    client, *_ = signed_in
    assert (await client.patch("/api/v1/users/me", json=body)).status_code == 422


async def test_change_password(signed_in):
    client, *_ = signed_in

    async def change(current, new):
        body = {"current_password": current, "new_password": new}
        return (await client.post("/api/v1/auth/change-password", json=body)).status_code

    assert await change("Wrong123", "NewPassword1") == 400
    assert await change(PASSWORD, "weak") == 422
    assert await change(PASSWORD, "NewPassword1") == 204
    # The old password has stopped working and the new one has started.
    assert await change(PASSWORD, "Another123") == 400
    assert await change("NewPassword1", "Another123") == 204


async def test_switched_off_pushes_are_not_sent(signed_in, db_engine, monkeypatch):
    client, user_id, _ = signed_in
    pushed = []
    monkeypatch.setattr(
        notifications_service, "send_push_notification", lambda *args: pushed.append(args[1])
    )
    await client.post("/api/v1/notifications/device-tokens", json={"token": "device-token-123", "platform": "android"})

    async def send(preferences):
        response = await client.patch(
            "/api/v1/users/me", json={"notification_preferences": preferences}
        )
        assert response.status_code == 200
        pushed.clear()
        async with async_sessionmaker(bind=db_engine, expire_on_commit=False)() as db:
            for kind in (NotificationType.POST_CREATED, NotificationType.POST_PUBLISHED):
                await notifications_service.notify(db, user_id, kind, kind.value, "message")
        return list(pushed)

    assert await send({}) == ["POST_CREATED", "POST_PUBLISHED"]
    assert await send({"published": False}) == ["POST_CREATED"]
    assert await send({"push_enabled": False}) == []
    # The in-app list still has every notification.
    assert len((await client.get("/api/v1/notifications")).json()) == 6

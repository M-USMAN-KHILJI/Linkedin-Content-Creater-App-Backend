import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules.notifications import repository as notifications_repo
from app.modules.users import repository as user_repository


async def _activate(db_engine, email: str) -> None:
    """Signup leaves is_active=False until the emailed activation link is
    followed; tests that only care about post-login behavior flip it
    directly instead of parsing an activation email."""
    session_factory = async_sessionmaker(bind=db_engine, expire_on_commit=False)
    async with session_factory() as db:
        user = await user_repository.get_by_email(db, email)
        user.is_active = True
        await db.commit()


@pytest.mark.asyncio
async def test_login_creates_an_in_app_notification(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    await _activate(db_engine, signup_payload["email"])
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": signup_payload["password"]},
    )
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    response = await client.get(
        "/api/v1/notifications", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    notifications = response.json()
    assert any(n["type"] == "LOGIN" for n in notifications)


@pytest.mark.asyncio
async def test_unread_count_reflects_new_notifications(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    await _activate(db_engine, signup_payload["email"])
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": signup_payload["password"]},
    )
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    count_response = await client.get("/api/v1/notifications/unread-count", headers=headers)
    assert count_response.status_code == 200
    assert count_response.json()["count"] >= 1


@pytest.mark.asyncio
async def test_mark_all_read_clears_unread_count(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    await _activate(db_engine, signup_payload["email"])
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": signup_payload["password"]},
    )
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    mark_read_response = await client.post("/api/v1/notifications/read-all", headers=headers)
    assert mark_read_response.status_code == 204

    count_response = await client.get("/api/v1/notifications/unread-count", headers=headers)
    assert count_response.json()["count"] == 0


@pytest.mark.asyncio
async def test_clear_all_removes_every_notification(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    await _activate(db_engine, signup_payload["email"])
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": signup_payload["password"]},
    )
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    clear_response = await client.delete("/api/v1/notifications", headers=headers)
    assert clear_response.status_code == 204

    list_response = await client.get("/api/v1/notifications", headers=headers)
    assert list_response.json() == []


@pytest.mark.asyncio
async def test_password_change_creates_a_notification(client, db_engine, signup_payload):
    from app.modules.auth import repository as otp_repository
    from app.modules.auth.otp import generate_otp_code, hash_otp_code
    from app.modules.users import repository as user_repository

    await client.post("/api/v1/auth/signup", json=signup_payload)
    email = signup_payload["email"]

    await client.post("/api/v1/auth/forgot-password", json={"email": email})

    code = generate_otp_code()
    session_factory = async_sessionmaker(bind=db_engine, expire_on_commit=False)
    async with session_factory() as db:
        user = await user_repository.get_by_email(db, email)
        otp = await otp_repository.get_latest_for_user(db, user.id)
        otp.code_hash = hash_otp_code(code)
        await db.commit()

    verify_response = await client.post(
        "/api/v1/auth/verify-otp", json={"email": email, "otp": code}
    )
    reset_token = verify_response.json()["reset_token"]

    reset_response = await client.post(
        "/api/v1/auth/reset-password",
        json={"reset_token": reset_token, "new_password": "NewPassword1"},
    )
    assert reset_response.status_code == 204

    await _activate(db_engine, email)
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "NewPassword1"},
    )
    token = login_response.json()["access_token"]

    notifications_response = await client.get(
        "/api/v1/notifications", headers={"Authorization": f"Bearer {token}"}
    )
    types = [n["type"] for n in notifications_response.json()]
    assert "PASSWORD_CHANGED" in types


@pytest.mark.asyncio
async def test_registering_a_device_token_is_idempotent(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    await _activate(db_engine, signup_payload["email"])
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": signup_payload["password"]},
    )
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    payload = {"token": "fcm-device-token-123", "platform": "android"}
    first = await client.post("/api/v1/notifications/device-tokens", json=payload, headers=headers)
    second = await client.post("/api/v1/notifications/device-tokens", json=payload, headers=headers)
    assert first.status_code == 204
    assert second.status_code == 204

    session_factory = async_sessionmaker(bind=db_engine, expire_on_commit=False)
    async with session_factory() as db:
        from app.modules.users import repository as user_repository

        user = await user_repository.get_by_email(db, signup_payload["email"])
        tokens = await notifications_repo.list_tokens_by_user(db, user.id)

    assert tokens == ["fcm-device-token-123"]


@pytest.mark.asyncio
async def test_unregistering_a_device_token_removes_it(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    await _activate(db_engine, signup_payload["email"])
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": signup_payload["password"]},
    )
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    await client.post(
        "/api/v1/notifications/device-tokens",
        json={"token": "fcm-device-token-xyz", "platform": "android"},
        headers=headers,
    )
    response = await client.delete(
        "/api/v1/notifications/device-tokens/fcm-device-token-xyz", headers=headers
    )
    assert response.status_code == 204


@pytest.mark.asyncio
async def test_notifications_require_authentication(client):
    response = await client.get("/api/v1/notifications")
    assert response.status_code == 401

import pytest

from app.modules.auth import repository as otp_repository
from app.modules.auth.otp import generate_otp_code, hash_otp_code
from app.modules.users import repository as user_repository


async def _trigger_forgot_password_and_read_code(client, db_engine, email: str) -> str:
    """
    forgot-password only logs the OTP (no email sender is wired up yet), so
    tests read the code the same way the real DB would store it: generate the
    same kind of code, overwrite the stored hash, and use that value. This
    exercises verify-otp/reset-password exactly as they run in production,
    without needing to capture stdout.
    """
    response = await client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert response.status_code == 204

    from sqlalchemy.ext.asyncio import async_sessionmaker

    session_factory = async_sessionmaker(bind=db_engine, expire_on_commit=False)
    code = generate_otp_code()
    async with session_factory() as db:
        user = await user_repository.get_by_email(db, email)
        otp = await otp_repository.get_latest_for_user(db, user.id)
        otp.code_hash = hash_otp_code(code)
        await db.commit()
    return code


@pytest.mark.asyncio
async def test_forgot_password_does_not_reveal_unknown_email(client):
    response = await client.post(
        "/api/v1/auth/forgot-password", json={"email": "nobody@example.com"}
    )
    assert response.status_code == 204


@pytest.mark.asyncio
async def test_full_password_reset_flow(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    email = signup_payload["email"]

    code = await _trigger_forgot_password_and_read_code(client, db_engine, email)

    verify_response = await client.post(
        "/api/v1/auth/verify-otp", json={"email": email, "otp": code}
    )
    assert verify_response.status_code == 200
    reset_token = verify_response.json()["reset_token"]

    reset_response = await client.post(
        "/api/v1/auth/reset-password",
        json={"reset_token": reset_token, "new_password": "NewPassword1"},
    )
    assert reset_response.status_code == 204

    old_login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": signup_payload["password"]},
    )
    assert old_login.status_code == 401

    new_login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "NewPassword1"},
    )
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_verify_otp_rejects_wrong_code(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    email = signup_payload["email"]
    await _trigger_forgot_password_and_read_code(client, db_engine, email)

    response = await client.post(
        "/api/v1/auth/verify-otp", json={"email": email, "otp": "000000"}
    )

    assert response.status_code in (400, 429)


@pytest.mark.asyncio
async def test_reset_password_rejects_tampered_token(client, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)

    response = await client.post(
        "/api/v1/auth/reset-password",
        json={"reset_token": "not-a-real-token", "new_password": "NewPassword1"},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_reset_password_rejects_weak_new_password(client, db_engine, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)
    email = signup_payload["email"]
    code = await _trigger_forgot_password_and_read_code(client, db_engine, email)

    verify_response = await client.post(
        "/api/v1/auth/verify-otp", json={"email": email, "otp": code}
    )
    reset_token = verify_response.json()["reset_token"]

    response = await client.post(
        "/api/v1/auth/reset-password",
        json={"reset_token": reset_token, "new_password": "weak"},
    )

    assert response.status_code == 422

import pytest


@pytest.mark.asyncio
async def test_login_succeeds_with_correct_credentials(client, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)

    response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": signup_payload["password"]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["user"]["email"] == signup_payload["email"]


@pytest.mark.asyncio
async def test_login_is_case_insensitive_for_email(client, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": signup_payload["email"].upper(),
            "password": signup_payload["password"],
        },
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_login_rejects_wrong_password(client, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)

    response = await client.post(
        "/api/v1/auth/login",
        json={"email": signup_payload["email"], "password": "WrongPass1"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


@pytest.mark.asyncio
async def test_login_rejects_unknown_email(client):
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "Password123"},
    )

    assert response.status_code == 401

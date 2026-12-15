import pytest


@pytest.mark.asyncio
async def test_signup_succeeds_and_returns_tokens(client, signup_payload):
    response = await client.post("/api/v1/auth/signup", json=signup_payload)

    assert response.status_code == 201
    body = response.json()
    assert body["access_token"]
    assert body["refresh_token"]
    assert body["user"]["email"] == signup_payload["email"]
    assert body["user"]["name"] == signup_payload["full_name"]
    assert "password" not in body["user"]


@pytest.mark.asyncio
async def test_signup_rejects_duplicate_email(client, signup_payload):
    first = await client.post("/api/v1/auth/signup", json=signup_payload)
    assert first.status_code == 201

    second = await client.post("/api/v1/auth/signup", json=signup_payload)
    assert second.status_code == 409
    assert "already exists" in second.json()["detail"]


@pytest.mark.asyncio
async def test_signup_is_case_insensitive_for_duplicate_email(client, signup_payload):
    await client.post("/api/v1/auth/signup", json=signup_payload)

    duplicate = {**signup_payload, "email": signup_payload["email"].upper()}
    response = await client.post("/api/v1/auth/signup", json=duplicate)

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_signup_rejects_invalid_email(client, signup_payload):
    payload = {**signup_payload, "email": "not-an-email"}
    response = await client.post("/api/v1/auth/signup", json=payload)

    assert response.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "password,expected_fragment",
    [
        ("short1A", "at least 8 characters"),
        ("alllowercase1", "uppercase letter"),
        ("ALLUPPERCASE1", "lowercase letter"),
        ("NoNumbersHere", "one number"),
    ],
)
async def test_signup_rejects_weak_passwords(
    client, signup_payload, password, expected_fragment
):
    payload = {**signup_payload, "password": password}
    response = await client.post("/api/v1/auth/signup", json=payload)

    assert response.status_code == 422
    assert expected_fragment in response.json()["detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "full_name",
    ["", "A", "John123", "John_Doe"],
)
async def test_signup_rejects_invalid_full_name(client, signup_payload, full_name):
    payload = {**signup_payload, "full_name": full_name}
    response = await client.post("/api/v1/auth/signup", json=payload)

    assert response.status_code == 422

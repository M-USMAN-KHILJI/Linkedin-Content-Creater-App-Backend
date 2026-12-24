import httpx
import pytest
from sqlalchemy import text

from app.core import api_keys
from app.core.security import create_access_token
from app.integrations.ai import image_generator, llm_client, research
from app.modules.admin import auth, key_check, service
from app.modules.admin.schemas import ApiKeyStatus

URL = "/api/v1/admin/api-keys"
LOGIN = {"email": "Boss@Example.com", "password": "admin-pass"}
NEW_KEY = "new-gemini-key-WXYZ"


@pytest.fixture(autouse=True)
def admin_settings(monkeypatch):
    for name, value in {
        "ADMIN_EMAIL": "boss@example.com",
        "ADMIN_PASSWORD": "admin-pass",
        "GEMINI_API_KEY": "env-gemini-key-1234",
        "TAVILY_API_KEY": "env-tavily-key-5678",
        "POLLINATIONS_API_KEY": "",
    }.items():
        monkeypatch.setattr(auth.settings, name, value)
    auth._failed_logins.clear()
    api_keys.set_saved_keys({})
    yield
    auth._failed_logins.clear()
    api_keys.set_saved_keys({})


@pytest.fixture
def verdict(monkeypatch):
    """What the provider says about a key."""
    answer = {"status": ApiKeyStatus(status="working", message="This key works.")}

    async def check(_provider, _key):
        return answer["status"]

    monkeypatch.setattr(service, "check_key", check)
    return answer


async def sign_in(client):
    response = await client.post("/api/v1/auth/login", json=LOGIN)
    assert response.status_code == 200 and response.json()["is_admin"] is True
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


async def test_only_the_admin_gets_in(client):
    user_token = create_access_token("5b8f3c1e-0000-4000-8000-000000000000")
    for header in ({}, {"Authorization": "Bearer nonsense"}, {"Authorization": f"Bearer {user_token}"}):
        for method, url in (("GET", URL), ("PUT", f"{URL}/gemini"), ("DELETE", f"{URL}/gemini"), ("POST", f"{URL}/gemini/check")):
            response = await client.request(method, url, headers=header, json={"api_key": NEW_KEY})
            assert response.status_code == 401
    await sign_in(client)
    assert (await client.get(URL)).status_code == 200
    # The admin session is not a normal user session.
    assert (await client.get("/api/v1/users/me")).status_code == 401


async def test_wrong_passwords_lock_the_admin_login(client):
    for _ in range(auth.MAX_FAILED_LOGINS):
        wrong = await client.post("/api/v1/auth/login", json={**LOGIN, "password": "nope"})
        assert wrong.status_code == 401
    assert (await client.post("/api/v1/auth/login", json=LOGIN)).status_code == 429


async def test_panel_is_off_without_a_password(client, monkeypatch):
    monkeypatch.setattr(auth.settings, "ADMIN_PASSWORD", "")
    response = await client.post("/api/v1/auth/login", json={**LOGIN, "password": "x"})
    assert response.status_code == 401


async def test_new_key_is_encrypted_hidden_and_used_everywhere(client, db_engine, verdict):
    await sign_in(client)
    for provider in ("gemini", "tavily", "pollinations"):
        saved = await client.put(f"{URL}/{provider}", json={"api_key": f"  {NEW_KEY}\n"})
        assert saved.status_code == 200
        assert api_keys.get_api_key(provider) == NEW_KEY
    for module in (llm_client, research, image_generator):
        assert module.get_api_key is api_keys.get_api_key

    listed = await client.get(URL)
    assert NEW_KEY not in listed.text
    assert [(k["source"], k["ending"], k["has_backup"]) for k in listed.json()] == [
        ("panel", "WXYZ", True), ("panel", "WXYZ", True), ("panel", "WXYZ", False),
    ]
    async with db_engine.connect() as connection:
        stored = (await connection.execute(text("select encrypted_key from api_keys"))).scalars().all()
    assert len(stored) == 3 and all(NEW_KEY not in value for value in stored)

    # A restarted backend finds the key again; another save replaces it.
    api_keys.set_saved_keys({})
    await client.get(URL)
    assert api_keys.get_api_key("gemini") == NEW_KEY
    await client.put(f"{URL}/gemini", json={"api_key": "second-gemini-key"})
    assert api_keys.get_api_key("gemini") == "second-gemini-key"

    assert (await client.delete(f"{URL}/gemini")).status_code == 204
    assert api_keys.get_api_key("gemini") == "env-gemini-key-1234"


@pytest.mark.parametrize("status", ["invalid", "limit_reached", "unknown"])
async def test_a_key_that_fails_its_check_changes_nothing(client, verdict, status):
    await sign_in(client)
    verdict["status"] = ApiKeyStatus(status=status, message="No.")
    response = await client.put(f"{URL}/gemini", json={"api_key": NEW_KEY})
    assert response.status_code == 400
    assert "old key is still in use" in response.json()["detail"]
    assert api_keys.get_api_key("gemini") == "env-gemini-key-1234"


async def test_text_that_is_not_a_key_is_refused(client, verdict):
    await sign_in(client)
    for value in ("", "short", "two words in here", "x" * 500):
        assert (await client.put(f"{URL}/tavily", json={"api_key": value})).status_code == 400
    assert (await client.put(f"{URL}/other", json={"api_key": NEW_KEY})).status_code == 422


@pytest.mark.parametrize(
    ("provider", "answers", "expected"),
    [
        ("gemini", [(200, {}), (200, {})], "working"),
        ("gemini", [(200, {}), (503, {})], "working"),
        ("gemini", [(200, {}), (429, {})], "limit_reached"),
        ("gemini", [(400, {})], "invalid"),
        ("tavily", [(200, {"account": {"plan_usage": 9, "plan_limit": 1000}})], "working"),
        ("tavily", [(200, {"account": {"plan_usage": 1000, "plan_limit": 1000}})], "limit_reached"),
        ("tavily", [(401, {})], "invalid"),
        ("pollinations", [(200, {"valid": True}), (403, {})], "working"),
        ("pollinations", [(200, {"valid": True}), (200, {"balance": 0})], "limit_reached"),
        ("pollinations", [(401, {})], "invalid"),
        ("pollinations", [(500, {})], "unknown"),
    ],
)
async def test_key_check_reads_each_service(monkeypatch, provider, answers, expected):
    remaining, real_client = list(answers), httpx.AsyncClient

    def handler(request):
        assert "secret-key" not in str(request.url)
        status, body = remaining.pop(0)
        return httpx.Response(status, json=body)

    monkeypatch.setattr(
        key_check.httpx, "AsyncClient",
        lambda **_: real_client(transport=httpx.MockTransport(handler)),
    )
    assert (await key_check.check_key(provider, "secret-key")).status == expected

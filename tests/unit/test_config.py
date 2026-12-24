import httpx
import pytest

from app.core.config import Settings
from app.integrations.email import sender

RAILWAY = {
    "RAILWAY_ENVIRONMENT_NAME": "production",
    "RAILWAY_PUBLIC_DOMAIN": "x.up.railway.app",
    "DATABASE_URL": "postgresql://u:p%40w@postgres.railway.internal:5432/railway",
    "JWT_SECRET_KEY": "k" * 40,
    "TOKEN_ENCRYPTION_KEY": "e",
    "ADMIN_PASSWORD": "long-enough-password",
    "LINKEDIN_REDIRECT_URI": "",
    "PUBLIC_URL": "",
}


def build(**changes):
    return Settings(_env_file=None, **{**RAILWAY, **changes})


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+asyncpg", "postgresql+psycopg"])
def test_any_postgres_address_works(scheme):
    url = build(DATABASE_URL=f"{scheme}://u:p%40w@db:5432/x").DATABASE_URL
    assert url == "postgresql+psycopg://u:p%40w@db:5432/x"


def test_addresses_and_files_follow_railway():
    settings = build(RAILWAY_VOLUME_MOUNT_PATH="/data")
    assert settings.LINKEDIN_REDIRECT_URI == "https://x.up.railway.app/api/v1/linkedin/callback"
    assert settings.MEDIA_ROOT == "/data"
    assert settings.ENVIRONMENT == "production"
    assert build(PUBLIC_URL="https://api.me.com/").PUBLIC_URL == "https://api.me.com"


@pytest.mark.parametrize(
    "bad",
    [
        {"DATABASE_URL": "postgresql://u:p@localhost:5432/x"},
        {"JWT_SECRET_KEY": "please-change-me-please-change-me-now"},
        {"TOKEN_ENCRYPTION_KEY": ""},
        {"ADMIN_PASSWORD": "short"},
        {"LINKEDIN_REDIRECT_URI": "http://127.0.0.1:8000/api/v1/linkedin/callback"},
    ],
)
def test_unsafe_settings_stop_a_deploy_but_not_local_work(bad):
    with pytest.raises(ValueError, match=next(iter(bad))):
        build(**bad)
    build(**bad, RAILWAY_ENVIRONMENT_NAME="")


def test_email_goes_over_https_when_brevo_is_set(monkeypatch):
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(url=url, key=headers["api-key"], **json)
        return httpx.Response(sent.pop("status", 201), text="no")

    monkeypatch.setattr(sender.httpx, "post", post)
    monkeypatch.setattr(sender.settings, "BREVO_API_KEY", "k")
    monkeypatch.setattr(sender.settings, "EMAIL_FROM", "Mavrick <me@example.com>")
    sender.send_email("you@example.com", "Hi", "text", "<b>html</b>")
    assert sent["url"].startswith("https://api.brevo.com/")
    assert sent["sender"] == {"name": "Mavrick", "email": "me@example.com"}
    assert sent["to"] == [{"email": "you@example.com"}]
    monkeypatch.setattr(sender.httpx, "post", lambda *a, **k: httpx.Response(401, text="no"))
    with pytest.raises(sender.EmailSendError):
        sender.send_email("you@example.com", "Hi", "text")

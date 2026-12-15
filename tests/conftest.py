import asyncio
import sys

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

# Must run before anything creates an event loop (see app/core/event_loop.py).
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.auth import service as auth_service  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch):
    """
    Tests must never hit real SMTP: it's slow, flaky, burns the real Gmail
    account's quota, and sends mail to fake addresses like
    alex.morgan@example.com. Every test gets a no-op stand-in automatically.
    """
    sent = []

    def fake_send(to_email, code, expires_in_minutes):
        sent.append({"to": to_email, "code": code, "expires_in_minutes": expires_in_minutes})

    monkeypatch.setattr(auth_service, "send_password_reset_otp_email", fake_send)
    return sent


@pytest_asyncio.fixture
async def db_engine():
    # A fresh in-memory SQLite database per test, isolated from the real
    # Postgres database and from every other test.
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_engine):
    session_factory = async_sessionmaker(bind=db_engine, expire_on_commit=False)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def signup_payload():
    return {
        "full_name": "Alex Morgan",
        "email": "alex.morgan@example.com",
        "password": "Password123",
    }

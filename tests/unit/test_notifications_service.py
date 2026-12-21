import uuid

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.modules.notifications import repository as notifications_repo
from app.modules.notifications import service as notifications_service
from app.modules.users.models import User
from app.shared.enums import NotificationType


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with session_factory() as session:
        user = User(
            id=uuid.uuid4(),
            name="Test User",
            email="test@example.com",
            password_hash="hash",
            is_active=True,
        )
        session.add(user)
        await session.commit()
        yield session, user.id

    await engine.dispose()


@pytest.mark.asyncio
async def test_notify_writes_an_in_app_notification_without_device_tokens(db_session):
    session, user_id = db_session

    notification = await notifications_service.notify(
        session, user_id, NotificationType.POST_CREATED, "Post ready", "Your post is ready."
    )

    assert notification.id is not None
    assert notification.is_read is False

    notifications = await notifications_service.list_notifications(session, user_id)
    assert len(notifications) == 1
    assert notifications[0].type == NotificationType.POST_CREATED.value


@pytest.mark.asyncio
async def test_unread_count_increases_with_each_notification(db_session):
    session, user_id = db_session

    await notifications_service.notify(
        session, user_id, NotificationType.LOGIN, "Login", "Signed in.", push=False
    )
    await notifications_service.notify(
        session, user_id, NotificationType.POST_PUBLISHED, "Published", "Live now."
    )

    count = await notifications_service.unread_count(session, user_id)
    assert count == 2


@pytest.mark.asyncio
async def test_mark_all_read_zeroes_the_unread_count(db_session):
    session, user_id = db_session
    await notifications_service.notify(
        session, user_id, NotificationType.POST_FAILED, "Failed", "Something broke.", push=False
    )

    await notifications_service.mark_all_read(session, user_id)

    assert await notifications_service.unread_count(session, user_id) == 0


@pytest.mark.asyncio
async def test_clear_all_removes_every_notification(db_session):
    session, user_id = db_session
    await notifications_service.notify(
        session, user_id, NotificationType.POST_REJECTED, "Rejected", "Not going out.", push=False
    )

    await notifications_service.clear_all(session, user_id)

    assert await notifications_service.list_notifications(session, user_id) == []


@pytest.mark.asyncio
async def test_notify_skips_push_when_no_device_tokens_registered(db_session):
    session, user_id = db_session

    # No device token registered for this user, so notify() must not attempt
    # a push and must still succeed at writing the in-app notification.
    notification = await notifications_service.notify(
        session, user_id, NotificationType.PASSWORD_CHANGED, "Changed", "Password changed."
    )

    assert notification is not None


@pytest.mark.asyncio
async def test_register_device_token_is_idempotent_per_token(db_session):
    session, user_id = db_session

    await notifications_service.register_device_token(session, user_id, "token-abc", "android")
    await notifications_service.register_device_token(session, user_id, "token-abc", "android")

    tokens = await notifications_repo.list_tokens_by_user(session, user_id)
    assert tokens == ["token-abc"]


@pytest.mark.asyncio
async def test_unregister_device_token_removes_it(db_session):
    session, user_id = db_session
    await notifications_service.register_device_token(session, user_id, "token-def", "ios")

    await notifications_service.unregister_device_token(session, user_id, "token-def")

    assert await notifications_repo.list_tokens_by_user(session, user_id) == []

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.models import DeviceToken, Notification


async def create_notification(db: AsyncSession, notification: Notification) -> Notification:
    db.add(notification)
    await db.commit()
    await db.refresh(notification)
    return notification


async def list_by_user(db: AsyncSession, user_id: uuid.UUID, limit: int = 100) -> list[Notification]:
    result = await db.execute(
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def count_unread(db: AsyncSession, user_id: uuid.UUID) -> int:
    result = await db.execute(
        select(Notification).where(
            Notification.user_id == user_id, Notification.is_read.is_(False)
        )
    )
    return len(result.scalars().all())


async def mark_all_read(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    await db.commit()


async def clear_all(db: AsyncSession, user_id: uuid.UUID) -> None:
    result = await db.execute(select(Notification).where(Notification.user_id == user_id))
    for notification in result.scalars().all():
        await db.delete(notification)
    await db.commit()


async def upsert_device_token(
    db: AsyncSession, user_id: uuid.UUID, token: str, platform: str
) -> DeviceToken:
    result = await db.execute(select(DeviceToken).where(DeviceToken.token == token))
    existing = result.scalar_one_or_none()
    if existing is not None:
        existing.user_id = user_id
        existing.platform = platform
        await db.commit()
        await db.refresh(existing)
        return existing

    device_token = DeviceToken(user_id=user_id, token=token, platform=platform)
    db.add(device_token)
    await db.commit()
    await db.refresh(device_token)
    return device_token


async def list_tokens_by_user(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    result = await db.execute(select(DeviceToken.token).where(DeviceToken.user_id == user_id))
    return list(result.scalars().all())


async def delete_device_token(db: AsyncSession, user_id: uuid.UUID, token: str) -> None:
    result = await db.execute(
        select(DeviceToken).where(DeviceToken.user_id == user_id, DeviceToken.token == token)
    )
    existing = result.scalar_one_or_none()
    if existing is not None:
        await db.delete(existing)
        await db.commit()


async def delete_tokens(db: AsyncSession, tokens: list[str]) -> None:
    if not tokens:
        return
    result = await db.execute(select(DeviceToken).where(DeviceToken.token.in_(tokens)))
    for device_token in result.scalars().all():
        await db.delete(device_token)
    await db.commit()

import asyncio
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.push.firebase import send_push_notification
from app.modules.notifications import repository as notifications_repo
from app.modules.notifications.models import Notification
from app.modules.notifications.schemas import NotificationOut
from app.modules.users import repository as user_repo
from app.shared.enums import NotificationType

# Which switch on the Profile screen controls each push. Types not listed
# here only follow the master switch.
PREFERENCE_BY_TYPE = {
    NotificationType.POST_CREATED: "post_ready",
    NotificationType.POST_ACCEPTED: "published",
    NotificationType.POST_PUBLISHED: "published",
    NotificationType.POST_REJECTED: "rejected_failed",
    NotificationType.POST_FAILED: "rejected_failed",
}


async def _wants_push(
    db: AsyncSession, user_id: uuid.UUID, notification_type: NotificationType
) -> bool:
    user = await user_repo.get_by_id(db, user_id)
    preferences = (user.notification_preferences if user else None) or {}
    switch = PREFERENCE_BY_TYPE.get(notification_type)
    return preferences.get("push_enabled", True) and preferences.get(switch, True)


async def notify(
    db: AsyncSession,
    user_id: uuid.UUID,
    notification_type: NotificationType,
    title: str,
    message: str,
    *,
    post_id: uuid.UUID | None = None,
    push: bool = True,
) -> Notification:
    """Write an in-app notification row, then (best-effort) fan it out as a
    push notification to every device registered for this user, unless they
    switched that kind of push off. A push
    failure never raises - the in-app notification has already been saved."""
    notification = Notification(
        user_id=user_id,
        type=notification_type.value,
        title=title,
        message=message,
        post_id=post_id,
    )
    notification = await notifications_repo.create_notification(db, notification)

    if push and await _wants_push(db, user_id, notification_type):
        tokens = await notifications_repo.list_tokens_by_user(db, user_id)
        if tokens:
            invalid_tokens = await asyncio.to_thread(
                send_push_notification,
                tokens,
                title,
                message,
                {"type": notification_type.value, "postId": str(post_id) if post_id else ""},
            )
            if invalid_tokens:
                await notifications_repo.delete_tokens(db, invalid_tokens)

    return notification


async def list_notifications(db: AsyncSession, user_id: uuid.UUID) -> list[NotificationOut]:
    notifications = await notifications_repo.list_by_user(db, user_id)
    return [_to_out(n) for n in notifications]


async def unread_count(db: AsyncSession, user_id: uuid.UUID) -> int:
    return await notifications_repo.count_unread(db, user_id)


async def mark_all_read(db: AsyncSession, user_id: uuid.UUID) -> None:
    await notifications_repo.mark_all_read(db, user_id)


async def clear_all(db: AsyncSession, user_id: uuid.UUID) -> None:
    await notifications_repo.clear_all(db, user_id)


async def register_device_token(db: AsyncSession, user_id: uuid.UUID, token: str, platform: str) -> None:
    await notifications_repo.upsert_device_token(db, user_id, token, platform)


async def unregister_device_token(db: AsyncSession, user_id: uuid.UUID, token: str) -> None:
    await notifications_repo.delete_device_token(db, user_id, token)


def _to_out(notification: Notification) -> NotificationOut:
    return NotificationOut(
        id=notification.id,
        type=notification.type,
        title=notification.title,
        message=notification.message,
        post_id=notification.post_id,
        is_read=notification.is_read,
        created_at=notification.created_at,
    )

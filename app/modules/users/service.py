import base64
import binascii

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.integrations.storage import get_storage_backend
from app.modules.linkedin import repository as linkedin_repo
from app.modules.users.models import User
from app.modules.users.schemas import NotificationPreferences, ProfileOut, ProfileUpdate

_IMAGE_TYPES = {
    b"\xff\xd8\xff": ("jpg", "image/jpeg"),
    b"\x89PNG\r\n\x1a\n": ("png", "image/png"),
}


class InvalidPhotoError(AppError):
    status_code = 422


async def get_profile(db: AsyncSession, user: User) -> ProfileOut:
    return ProfileOut(
        id=str(user.id),
        name=user.name,
        email=user.email,
        avatar_url=await _avatar_url(db, user),
        notification_preferences=NotificationPreferences(**(user.notification_preferences or {})),
    )


async def update_profile(db: AsyncSession, user: User, payload: ProfileUpdate) -> ProfileOut:
    if payload.photo_base64:
        user.avatar_path = await _save_photo(user, payload.photo_base64)
    elif payload.remove_photo:
        user.avatar_path = ""
    if payload.name:
        user.name = payload.name
    if payload.notification_preferences:
        user.notification_preferences = payload.notification_preferences.model_dump()

    await db.commit()
    await db.refresh(user)
    return await get_profile(db, user)


async def _avatar_url(db: AsyncSession, user: User) -> str | None:
    if user.avatar_path:
        # The file name stays the same, so the version makes the app load a new photo.
        version = int(user.updated_at.timestamp())
        return f"{get_storage_backend().url_for(user.avatar_path)}?v={version}"
    if user.avatar_path is None:
        account = await linkedin_repo.get_by_user_id(db, user.id)
        return account.profile_picture if account else None
    return None


async def _save_photo(user: User, photo_base64: str) -> str:
    try:
        data = base64.b64decode(photo_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidPhotoError("The photo could not be read") from exc

    for signature, (extension, content_type) in _IMAGE_TYPES.items():
        if data.startswith(signature):
            path = f"avatars/{user.id}.{extension}"
            await get_storage_backend().save(path, data, content_type)
            return path
    raise InvalidPhotoError("Use a JPEG or PNG photo")

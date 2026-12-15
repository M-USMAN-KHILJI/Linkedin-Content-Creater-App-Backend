import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import PasswordResetOtp


async def delete_existing_for_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    # Only one active reset attempt per user; a new request invalidates any
    # previous one rather than stacking rows.
    await db.execute(delete(PasswordResetOtp).where(PasswordResetOtp.user_id == user_id))


async def create_otp(
    db: AsyncSession, user_id: uuid.UUID, code_hash: str, expires_in_minutes: int
) -> PasswordResetOtp:
    await delete_existing_for_user(db, user_id)
    otp = PasswordResetOtp(
        user_id=user_id,
        code_hash=code_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=expires_in_minutes),
    )
    db.add(otp)
    await db.flush()
    return otp


async def get_latest_for_user(db: AsyncSession, user_id: uuid.UUID) -> PasswordResetOtp | None:
    result = await db.execute(
        select(PasswordResetOtp)
        .where(PasswordResetOtp.user_id == user_id)
        .order_by(PasswordResetOtp.created_at.desc())
    )
    return result.scalars().first()


async def get_by_id(db: AsyncSession, otp_id: uuid.UUID) -> PasswordResetOtp | None:
    result = await db.execute(select(PasswordResetOtp).where(PasswordResetOtp.id == otp_id))
    return result.scalar_one_or_none()


async def delete_otp(db: AsyncSession, otp: PasswordResetOtp) -> None:
    await db.delete(otp)
    await db.flush()

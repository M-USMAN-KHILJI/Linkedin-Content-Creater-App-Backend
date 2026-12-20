import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.linkedin.models import SocialAccount


async def get_by_provider_user_id(
    db: AsyncSession, provider: str, provider_user_id: str
) -> SocialAccount | None:
    result = await db.execute(
        select(SocialAccount).where(
            SocialAccount.provider == provider,
            SocialAccount.provider_user_id == provider_user_id,
        )
    )
    return result.scalar_one_or_none()


async def get_by_user_id(
    db: AsyncSession, user_id: uuid.UUID, provider: str = "linkedin"
) -> SocialAccount | None:
    result = await db.execute(
        select(SocialAccount).where(
            SocialAccount.user_id == user_id,
            SocialAccount.provider == provider,
        )
    )
    return result.scalar_one_or_none()


async def upsert_social_account(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    provider_user_id: str,
    name: str,
    email: str | None,
    profile_picture: str | None,
    encrypted_access_token: str,
    encrypted_refresh_token: str | None,
    token_expires_at: datetime | None,
    granted_scopes: str | None,
) -> SocialAccount:
    account = await get_by_provider_user_id(db, "linkedin", provider_user_id)
    if account is None:
        account = SocialAccount(
            user_id=user_id,
            provider="linkedin",
            provider_user_id=provider_user_id,
            name=name,
            email=email,
            profile_picture=profile_picture,
            access_token=encrypted_access_token,
            refresh_token=encrypted_refresh_token,
            token_expires_at=token_expires_at,
            granted_scopes=granted_scopes,
        )
        db.add(account)
    else:
        account.name = name
        account.email = email
        account.profile_picture = profile_picture
        account.access_token = encrypted_access_token
        if encrypted_refresh_token is not None:
            account.refresh_token = encrypted_refresh_token
        account.token_expires_at = token_expires_at
        account.granted_scopes = granted_scopes
    await db.flush()
    return account


async def delete_by_user_id(
    db: AsyncSession, user_id: uuid.UUID, provider: str = "linkedin"
) -> bool:
    account = await get_by_user_id(db, user_id, provider=provider)
    if account is None:
        return False
    await db.delete(account)
    await db.flush()
    return True

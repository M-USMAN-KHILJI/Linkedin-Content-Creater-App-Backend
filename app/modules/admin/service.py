import logging
import re

from cryptography.fernet import InvalidToken
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.api_keys import ENV_NAMES, Provider, get_api_key, set_saved_keys
from app.core.config import settings
from app.core.exceptions import AppError
from app.modules.admin.key_check import check_key
from app.modules.admin.models import ApiKey
from app.modules.admin.schemas import ApiKeyOut, ApiKeyStatus
from app.modules.linkedin.service import decrypt_token, encrypt_token

logger = logging.getLogger(__name__)

KEY_PATTERN = re.compile(r"[\x21-\x7e]{12,400}")
SHOWN_CHARS = 4


class ApiKeyRejectedError(AppError):
    status_code = 400


async def load_saved_keys(db: AsyncSession) -> dict[str, ApiKey]:
    """Put the keys saved in the panel to use. Called before each post, so that a change
    reaches every running copy of the backend."""
    rows = {row.provider: row for row in await db.scalars(select(ApiKey))}
    keys = {}
    for provider, row in rows.items():
        try:
            keys[provider] = decrypt_token(row.encrypted_key)
        except InvalidToken:
            logger.error("The saved %s key can't be read: TOKEN_ENCRYPTION_KEY changed", provider)
    set_saved_keys(keys)
    return {provider: row for provider, row in rows.items() if provider in keys}


async def list_keys(db: AsyncSession) -> list[ApiKeyOut]:
    rows = await load_saved_keys(db)
    result = []
    for provider, env_name in ENV_NAMES.items():
        row, key, env_key = rows.get(provider), get_api_key(provider), getattr(settings, env_name)
        result.append(
            ApiKeyOut(
                provider=provider,
                source="panel" if row else "env" if env_key else "none",
                ending=key[-SHOWN_CHARS:],
                has_backup=bool(env_key),
                updated_at=row.updated_at if row else None,
            )
        )
    return result


async def save_key(db: AsyncSession, provider: Provider, raw_key: str) -> ApiKeyStatus:
    """Save the key only if its provider accepts it; otherwise the old one stays in use."""
    key = raw_key.strip()
    if not KEY_PATTERN.fullmatch(key):
        raise ApiKeyRejectedError("This doesn't look like an API key. Paste the whole key.")
    status = await check_key(provider, key)
    if status.status != "working":
        raise ApiKeyRejectedError(f"{status.message} Your old key is still in use.")

    row = await db.scalar(select(ApiKey).where(ApiKey.provider == provider))
    if row is None:
        db.add(ApiKey(provider=provider, encrypted_key=encrypt_token(key)))
    else:
        row.encrypted_key = encrypt_token(key)
    await db.commit()
    await load_saved_keys(db)
    return status


async def remove_key(db: AsyncSession, provider: Provider) -> None:
    await db.execute(delete(ApiKey).where(ApiKey.provider == provider))
    await db.commit()
    await load_saved_keys(db)


async def check_current_key(db: AsyncSession, provider: Provider) -> ApiKeyStatus:
    await load_saved_keys(db)
    key = get_api_key(provider)
    if not key:
        return ApiKeyStatus(status="invalid", message="No key has been added yet.")
    return await check_key(provider, key)

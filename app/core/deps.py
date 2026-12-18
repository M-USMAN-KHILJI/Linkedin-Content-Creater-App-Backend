import uuid

import jwt
from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidCredentialsError
from app.core.security import decode_token
from app.db.session import get_db
from app.modules.users import repository as user_repo
from app.modules.users.models import User


async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise InvalidCredentialsError("Missing or invalid Authorization header")

    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token)
    except jwt.PyJWTError as exc:
        raise InvalidCredentialsError("Invalid or expired access token") from exc

    if payload.get("type") != "access":
        raise InvalidCredentialsError("Invalid or expired access token")

    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise InvalidCredentialsError("Invalid or expired access token") from exc

    user = await user_repo.get_by_id(db, user_id)
    if user is None or not user.is_active:
        raise InvalidCredentialsError("Invalid or expired access token")

    return user

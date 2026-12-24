"""The admin signs in with ADMIN_EMAIL and ADMIN_PASSWORD from .env, not a row in `users`."""

import hmac
import time

import jwt
from fastapi import Header

from app.core.config import settings
from app.core.exceptions import AppError, InvalidCredentialsError
from app.core.security import create_admin_token, decode_token
from app.modules.auth.schemas import TokenResponse, UserPublic

MAX_FAILED_LOGINS = 5
LOCK_SECONDS = 15 * 60
_failed_logins: list[float] = []


class TooManyLoginsError(AppError):
    status_code = 429


def is_admin_email(email: str) -> bool:
    return bool(settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD) and (
        email.strip().lower() == settings.ADMIN_EMAIL.strip().lower()
    )


def login(password: str) -> TokenResponse:
    now = time.monotonic()
    _failed_logins[:] = [t for t in _failed_logins if now - t < LOCK_SECONDS]
    if len(_failed_logins) >= MAX_FAILED_LOGINS:
        raise TooManyLoginsError("Too many wrong passwords. Try again in 15 minutes.")
    if not hmac.compare_digest(password.encode(), settings.ADMIN_PASSWORD.encode()):
        _failed_logins.append(now)
        raise InvalidCredentialsError("Incorrect email or password")
    _failed_logins.clear()
    return TokenResponse(
        access_token=create_admin_token(),
        refresh_token="",
        user=UserPublic(id="admin", name="Admin", email=settings.ADMIN_EMAIL),
        is_admin=True,
    )


async def require_admin(authorization: str | None = Header(default=None)) -> None:
    scheme, _, token = (authorization or "").partition(" ")
    try:
        payload = decode_token(token.strip()) if scheme.lower() == "bearer" else {}
    except jwt.PyJWTError:
        payload = {}
    if payload.get("type") != "admin" or not is_admin_email(payload.get("sub", "")):
        raise InvalidCredentialsError("Please sign in as admin again")

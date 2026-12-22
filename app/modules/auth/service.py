import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import (
    AccountNotActivatedError,
    EmailAlreadyRegisteredError,
    InvalidActivationTokenError,
    InvalidCredentialsError,
    InvalidOtpError,
    InvalidResetTokenError,
    OtpExpiredError,
    TooManyOtpAttemptsError,
    UserNotFoundError,
    WrongCurrentPasswordError,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.integrations.email.sender import (
    EmailSendError,
    send_account_activation_email,
    send_password_reset_otp_email,
)
from app.modules.auth import repository as otp_repository
from app.modules.auth.otp import generate_otp_code, hash_otp_code, verify_otp_code
from app.modules.notifications.service import notify
from app.shared.enums import NotificationType
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RefreshRequest,
    RefreshResponse,
    ResetPasswordRequest,
    SignupRequest,
    SignupResponse,
    TokenResponse,
    UserPublic,
    VerifyOtpRequest,
    VerifyOtpResponse,
)
from app.modules.users import repository as user_repository
from app.modules.users.models import User

_RESET_TOKEN_TYPE = "password_reset"
_ACTIVATION_TOKEN_TYPE = "account_activation"
_MAX_OTP_ATTEMPTS = 5

logger = logging.getLogger(__name__)


def _to_token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
        user=UserPublic(id=str(user.id), name=user.name, email=user.email),
    )


def _create_activation_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "type": _ACTIVATION_TOKEN_TYPE,
        "iat": now,
        "exp": now + timedelta(hours=24),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


async def signup(db: AsyncSession, payload: SignupRequest) -> SignupResponse:
    existing = await user_repository.get_by_email(db, payload.email)
    if existing is not None:
        raise EmailAlreadyRegisteredError("An account with this email already exists")

    user = await user_repository.create_user(
        db,
        name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    await db.commit()

    token = _create_activation_token(str(user.id))
    activation_url = f"http://127.0.0.1:8000{settings.API_V1_PREFIX}/auth/activate?token={token}"
    try:
        await asyncio.to_thread(send_account_activation_email, user.email, activation_url)
    except EmailSendError:
        logger.exception("Failed to send activation email to %s", user.email)
        if settings.ENVIRONMENT != "production":
            print(f"[dev] Account activation link for {user.email}: {activation_url}")

    return SignupResponse(
        message=f"Activate your account through the link we sent to {user.email}",
        email=user.email,
    )


async def activate_account(db: AsyncSession, token: str) -> None:
    try:
        claims = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise InvalidActivationTokenError("Activation link is invalid or has expired") from exc

    if claims.get("type") != _ACTIVATION_TOKEN_TYPE:
        raise InvalidActivationTokenError("Activation link is invalid")

    user_id_str = claims.get("sub")
    if not user_id_str:
        raise InvalidActivationTokenError("Activation link is invalid")

    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError as exc:
        raise InvalidActivationTokenError("Activation link is invalid") from exc

    user = await user_repository.get_by_id(db, user_id)
    if user is None:
        raise UserNotFoundError("Account not found")

    if not user.is_active:
        user.is_active = True
        await db.commit()


async def login(db: AsyncSession, payload: LoginRequest) -> TokenResponse:
    user = await user_repository.get_by_email(db, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise InvalidCredentialsError("Incorrect email or password")
    if not user.is_active:
        raise AccountNotActivatedError(
            "Please activate your account first. Check your email for the activation link."
        )
    await notify(
        db,
        user.id,
        NotificationType.LOGIN,
        "New login",
        "You just signed in to LinkedIn AI Studio.",
        push=False,
    )
    return _to_token_response(user)


async def refresh(db: AsyncSession, payload: RefreshRequest) -> RefreshResponse:
    try:
        token_payload = decode_token(payload.refresh_token)
    except jwt.PyJWTError as exc:
        raise InvalidCredentialsError("Invalid or expired refresh token") from exc

    if token_payload.get("type") != "refresh":
        raise InvalidCredentialsError("Invalid or expired refresh token")

    try:
        user_id = uuid.UUID(token_payload["sub"])
    except (KeyError, ValueError) as exc:
        raise InvalidCredentialsError("Invalid or expired refresh token") from exc

    user = await user_repository.get_by_id(db, user_id)
    if user is None or not user.is_active:
        raise InvalidCredentialsError("Invalid or expired refresh token")

    return RefreshResponse(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
    )


async def forgot_password(db: AsyncSession, payload: ForgotPasswordRequest) -> None:
    user = await user_repository.get_by_email(db, payload.email)
    if user is None:
        # Do not reveal whether the email exists; the caller always sees success.
        return

    code = generate_otp_code()
    await otp_repository.create_otp(
        db,
        user_id=user.id,
        code_hash=hash_otp_code(code),
        expires_in_minutes=settings.PASSWORD_RESET_OTP_EXPIRE_MINUTES,
    )
    await db.commit()

    try:
        # smtplib is blocking; run it off the event loop so one slow SMTP
        # connection can't stall every other request being served.
        await asyncio.to_thread(
            send_password_reset_otp_email,
            user.email,
            code,
            settings.PASSWORD_RESET_OTP_EXPIRE_MINUTES,
        )
    except EmailSendError:
        # The caller always sees a plain success response regardless (so we
        # never reveal whether an email exists); log server-side so a broken
        # SMTP config is still visible to us.
        logger.exception("Failed to send password reset OTP email to %s", user.email)
        # Also surface the code in dev so the flow stays testable without email.
        if settings.ENVIRONMENT != "production":
            print(f"[dev] Password reset OTP for {user.email}: {code}")


async def verify_otp(db: AsyncSession, payload: VerifyOtpRequest) -> VerifyOtpResponse:
    user = await user_repository.get_by_email(db, payload.email)
    if user is None:
        raise UserNotFoundError("No account found for this email")

    otp = await otp_repository.get_latest_for_user(db, user.id)
    if otp is None:
        raise InvalidOtpError("Request a new verification code")

    if otp.attempts >= _MAX_OTP_ATTEMPTS:
        raise TooManyOtpAttemptsError("Too many attempts. Request a new verification code")

    expires_at = otp.expires_at
    if expires_at.tzinfo is None:
        # SQLite (used in tests) doesn't preserve timezone-aware datetimes;
        # the value was always stored as UTC, so treat a naive read as UTC.
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > expires_at:
        raise OtpExpiredError("This verification code has expired")

    if not verify_otp_code(payload.otp, otp.code_hash):
        otp.attempts += 1
        await db.commit()
        raise InvalidOtpError("Incorrect verification code")

    otp.is_verified = True
    await db.commit()

    now = datetime.now(timezone.utc)
    reset_token = jwt.encode(
        {
            "sub": str(user.id),
            "otp_id": str(otp.id),
            "type": _RESET_TOKEN_TYPE,
            "iat": now,
            "exp": now + timedelta(minutes=settings.PASSWORD_RESET_OTP_EXPIRE_MINUTES),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    return VerifyOtpResponse(reset_token=reset_token)


async def reset_password(db: AsyncSession, payload: ResetPasswordRequest) -> None:
    try:
        decoded = jwt.decode(
            payload.reset_token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
    except jwt.PyJWTError as exc:
        raise InvalidResetTokenError("This reset link is invalid or has expired") from exc

    if decoded.get("type") != _RESET_TOKEN_TYPE:
        raise InvalidResetTokenError("This reset link is invalid or has expired")

    user = await user_repository.get_by_id(db, uuid.UUID(decoded["sub"]))
    otp = await otp_repository.get_by_id(db, uuid.UUID(decoded["otp_id"]))
    if user is None or otp is None or not otp.is_verified or otp.user_id != user.id:
        raise InvalidResetTokenError("This reset link is invalid or has expired")

    await user_repository.update_password(db, user, hash_password(payload.new_password))
    await otp_repository.delete_otp(db, otp)
    await db.commit()

    await _notify_password_changed(db, user)


async def change_password(db: AsyncSession, user: User, payload: ChangePasswordRequest) -> None:
    if not verify_password(payload.current_password, user.password_hash):
        raise WrongCurrentPasswordError("Current password is incorrect")

    await user_repository.update_password(db, user, hash_password(payload.new_password))
    await db.commit()
    await _notify_password_changed(db, user)


async def _notify_password_changed(db: AsyncSession, user: User) -> None:
    await notify(
        db,
        user.id,
        NotificationType.PASSWORD_CHANGED,
        "Password changed",
        "Your account password was changed. If this wasn't you, reset it again immediately.",
    )

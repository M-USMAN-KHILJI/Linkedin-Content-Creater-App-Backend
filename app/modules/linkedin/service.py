import base64
import hashlib
import secrets
import urllib.parse
from datetime import datetime, timedelta, timezone

import httpx
import jwt
from cryptography.fernet import Fernet
from jwt import PyJWKClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppError
from app.core.security import create_access_token, create_refresh_token, hash_password
from app.modules.auth.schemas import TokenResponse, UserPublic
from app.modules.linkedin import repository as linkedin_repo
from app.modules.users import repository as user_repo

LINKEDIN_AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
LINKEDIN_TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
LINKEDIN_USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
LINKEDIN_JWKS_URL = "https://www.linkedin.com/oauth/openid/jwks"
LINKEDIN_SCOPES = "openid profile email w_member_social"

# Short-lived in-memory store for one-time exchange codes.
_exchange_codes: dict[str, TokenResponse] = {}


def _get_fernet() -> Fernet:
    key = settings.TOKEN_ENCRYPTION_KEY
    if not key:
        # Derive a deterministic 32-byte Fernet key from JWT_SECRET_KEY in dev.
        digest = hashlib.sha256(settings.JWT_SECRET_KEY.encode()).digest()
        key = base64.urlsafe_b64encode(digest).decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_token(raw_token: str) -> str:
    return _get_fernet().encrypt(raw_token.encode()).decode()


def decrypt_token(encrypted_token: str) -> str:
    return _get_fernet().decrypt(encrypted_token.encode()).decode()


class LinkedInNotConnectedError(AppError):
    status_code = 409


async def get_publishing_credentials(db: AsyncSession, user_id) -> tuple[str, str]:
    """Return (access_token, person_urn) for the user's connected LinkedIn
    account, raising a clean error if it's missing or its token has expired."""
    account = await linkedin_repo.get_by_user_id(db, user_id)
    if account is None:
        raise LinkedInNotConnectedError("Connect your LinkedIn account before publishing")

    if account.token_expires_at and account.token_expires_at <= datetime.now(timezone.utc):
        raise LinkedInNotConnectedError(
            "Your LinkedIn connection has expired. Reconnect LinkedIn and try again"
        )

    access_token = decrypt_token(account.access_token)
    person_urn = f"urn:li:person:{account.provider_user_id}"
    return access_token, person_urn


def build_authorization_url() -> dict[str, str]:
    if not settings.LINKEDIN_CLIENT_ID or not settings.LINKEDIN_CLIENT_SECRET:
        raise AppError("LinkedIn OAuth is not configured on the server")

    nonce = secrets.token_urlsafe(24)
    state = jwt.encode(
        {
            "nonce": nonce,
            "type": "linkedin_oauth_state",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    params = {
        "response_type": "code",
        "client_id": settings.LINKEDIN_CLIENT_ID,
        "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
        "state": state,
        "scope": LINKEDIN_SCOPES,
        "nonce": nonce,
    }
    url = f"{LINKEDIN_AUTH_URL}?{urllib.parse.urlencode(params)}"
    return {"authorization_url": url, "state": state}


async def handle_callback(db: AsyncSession, code: str, state: str) -> str:
    try:
        state_data = jwt.decode(
            state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
    except jwt.PyJWTError as exc:
        raise AppError("Invalid or expired LinkedIn OAuth state") from exc

    if state_data.get("type") != "linkedin_oauth_state":
        raise AppError("Invalid LinkedIn OAuth state")

    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(
            LINKEDIN_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
                "client_id": settings.LINKEDIN_CLIENT_ID,
                "client_secret": settings.LINKEDIN_CLIENT_SECRET,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_resp.status_code != 200:
            raise AppError(
                f"Failed to exchange LinkedIn authorization code: {token_resp.text}"
            )

        token_data = token_resp.json()
        li_access_token = token_data.get("access_token")
        if not li_access_token:
            raise AppError("LinkedIn did not return an access token")

        id_token = token_data.get("id_token")
        if id_token:
            jwk_client = PyJWKClient(LINKEDIN_JWKS_URL)
            signing_key = jwk_client.get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                signing_key.key,
                algorithms=["RS256"],
                audience=settings.LINKEDIN_CLIENT_ID,
                issuer="https://www.linkedin.com/oauth",
            )
            if claims.get("nonce") and claims.get("nonce") != state_data["nonce"]:
                raise AppError("Invalid OpenID Connect nonce")

        userinfo_resp = await client.get(
            LINKEDIN_USERINFO_URL,
            headers={"Authorization": f"Bearer {li_access_token}"},
        )
        if userinfo_resp.status_code != 200:
            raise AppError("Failed to fetch LinkedIn user profile")
        profile = userinfo_resp.json()

    sub = profile.get("sub")
    if not sub:
        raise AppError("LinkedIn profile missing unique identifier (sub)")

    name = profile.get("name") or f"{profile.get('given_name', '')} {profile.get('family_name', '')}".strip() or "LinkedIn User"
    email = profile.get("email")
    picture = profile.get("picture")

    social_account = await linkedin_repo.get_by_provider_user_id(db, "linkedin", sub)
    user = None
    if social_account is not None:
        user = await user_repo.get_by_id(db, social_account.user_id)

    if user is None and email:
        user = await user_repo.get_by_email(db, email)

    if user is None:
        fallback_email = email or f"{sub}@linkedin.local"
        user = await user_repo.create_user(
            db,
            name=name,
            email=fallback_email,
            password_hash=hash_password(secrets.token_urlsafe(32)),
        )
        user.is_active = True
    elif not user.is_active:
        user.is_active = True

    expires_in = token_data.get("expires_in")
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
        if expires_in
        else None
    )
    li_refresh_token = token_data.get("refresh_token")

    await linkedin_repo.upsert_social_account(
        db,
        user_id=user.id,
        provider_user_id=sub,
        name=name,
        email=email,
        profile_picture=picture,
        encrypted_access_token=encrypt_token(li_access_token),
        encrypted_refresh_token=encrypt_token(li_refresh_token) if li_refresh_token else None,
        token_expires_at=expires_at,
        granted_scopes=token_data.get("scope") or LINKEDIN_SCOPES,
    )
    await db.commit()

    app_tokens = TokenResponse(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
        user=UserPublic(
            id=str(user.id),
            name=user.name,
            email=user.email,
            avatar_url=picture,
        ),
    )
    one_time_code = secrets.token_urlsafe(32)
    _exchange_codes[one_time_code] = app_tokens
    return one_time_code


def exchange_one_time_code(code: str) -> TokenResponse:
    tokens = _exchange_codes.pop(code, None)
    if tokens is None:
        raise AppError("Invalid or expired LinkedIn login code")
    return tokens


async def disconnect_account(db: AsyncSession, user_id) -> bool:
    removed = await linkedin_repo.delete_by_user_id(db, user_id)
    await db.commit()
    return removed

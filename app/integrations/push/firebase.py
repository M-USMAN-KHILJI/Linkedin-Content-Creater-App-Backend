import logging

import firebase_admin
from firebase_admin import credentials, messaging

from app.core.config import settings

logger = logging.getLogger(__name__)

_app: firebase_admin.App | None = None


def _get_app() -> firebase_admin.App | None:
    global _app
    if _app is not None:
        return _app

    if not settings.FIREBASE_PROJECT_ID or not settings.FIREBASE_PRIVATE_KEY:
        logger.warning("Firebase credentials are not configured; push notifications are disabled")
        return None

    cert = {
        "type": "service_account",
        "project_id": settings.FIREBASE_PROJECT_ID,
        "private_key_id": settings.FIREBASE_PRIVATE_KEY_ID,
        "private_key": settings.FIREBASE_PRIVATE_KEY.replace("\\n", "\n"),
        "client_email": settings.FIREBASE_CLIENT_EMAIL,
        "client_id": settings.FIREBASE_CLIENT_ID,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_x509_cert_url": (
            "https://www.googleapis.com/robot/v1/metadata/x509/"
            f"{settings.FIREBASE_CLIENT_EMAIL.replace('@', '%40')}"
        ),
    }
    try:
        _app = firebase_admin.initialize_app(credentials.Certificate(cert))
    except ValueError:
        logger.exception("Invalid Firebase credentials; push notifications are disabled")
        return None
    return _app


def send_push_notification(
    tokens: list[str], title: str, body: str, data: dict[str, str] | None = None
) -> list[str]:
    """Send a push notification to each device token. Returns the subset of
    tokens that turned out to be invalid/unregistered, so callers can prune
    them from storage."""
    app = _get_app()
    if app is None or not tokens:
        return []

    invalid_tokens: list[str] = []
    for token in tokens:
        message = messaging.Message(
            notification=messaging.Notification(title=title, body=body),
            data=data or {},
            token=token,
        )
        try:
            messaging.send(message, app=app)
        except (messaging.UnregisteredError, messaging.SenderIdMismatchError):
            invalid_tokens.append(token)
        except Exception:  # noqa: BLE001 - a push failure must never break the caller's flow
            logger.exception("Failed to send push notification to a device token")

    return invalid_tokens

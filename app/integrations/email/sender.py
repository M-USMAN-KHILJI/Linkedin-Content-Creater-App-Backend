import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings
from app.integrations.email.templates import (
    render_password_reset_otp_text,
    render_password_reset_otp_html,
)


class EmailSendError(Exception):
    pass


def send_email(to_email: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    """
    Sends an email over SMTP (Gmail by default; see .env's SMTP_* settings).
    When html_body is given, the message is multipart/alternative so clients
    that render HTML show the styled version and everything else falls back
    to text_body. Raises EmailSendError if SMTP isn't configured or the send
    fails, so callers can decide whether that should fail the request.
    """
    if not settings.SMTP_HOST or not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        raise EmailSendError("SMTP is not configured (SMTP_HOST/SMTP_USER/SMTP_PASSWORD)")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.EMAIL_FROM or settings.SMTP_USER
    message["To"] = to_email
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            smtp.starttls(context=context)
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(message)
    except Exception as exc:
        raise EmailSendError(f"Failed to send email: {exc}") from exc


def send_password_reset_otp_email(to_email: str, code: str, expires_in_minutes: int) -> None:
    subject = "Your LinkedIn AI Studio verification code"
    send_email(
        to_email,
        subject,
        text_body=render_password_reset_otp_text(code, expires_in_minutes),
        html_body=render_password_reset_otp_html(code, expires_in_minutes),
    )

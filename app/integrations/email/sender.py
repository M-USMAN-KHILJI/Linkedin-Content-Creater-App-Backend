import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr

import httpx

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
    if settings.BREVO_API_KEY:
        _send_with_brevo(to_email, subject, text_body, html_body)
        return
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


def _send_with_brevo(to_email: str, subject: str, text_body: str, html_body: str | None) -> None:
    name, address = parseaddr(settings.EMAIL_FROM or settings.SMTP_USER)
    if not address:
        raise EmailSendError("EMAIL_FROM is not configured")
    message = {
        "sender": {"name": name or "Mavrick", "email": address},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": text_body,
    }
    if html_body:
        message["htmlContent"] = html_body
    try:
        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.BREVO_API_KEY},
            json=message,
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise EmailSendError(f"Failed to send email: {type(exc).__name__}") from exc
    if response.is_error:
        raise EmailSendError(f"Brevo refused the email ({response.status_code}): {response.text}")


def send_password_reset_otp_email(to_email: str, code: str, expires_in_minutes: int) -> None:
    subject = "Your LinkedIn AI Studio verification code"
    send_email(
        to_email,
        subject,
        text_body=render_password_reset_otp_text(code, expires_in_minutes),
        html_body=render_password_reset_otp_html(code, expires_in_minutes),
    )


def send_account_activation_email(to_email: str, activation_url: str) -> None:
    subject = "Activate your LinkedIn AI Studio account"
    text_body = (
        "Welcome to LinkedIn AI Studio!\n\n"
        "Please activate your account by opening the link below:\n"
        f"{activation_url}\n\n"
        "This link expires in 24 hours."
    )
    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f1f5f9;padding:40px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#ffffff;border-radius:16px;overflow:hidden;box-shadow:0 4px 24px rgba(15,23,42,0.08);border:1px solid #e2e8f0;">
          <tr>
            <td style="background:linear-gradient(135deg,#0a66c2 0%,#004182 100%);padding:32px 32px 28px;text-align:center;">
              <div style="display:inline-block;background-color:rgba(255,255,255,0.16);color:#ffffff;font-size:12px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;padding:6px 14px;border-radius:999px;margin-bottom:12px;">
                LinkedIn AI Studio
              </div>
              <h1 style="margin:0;color:#ffffff;font-size:24px;font-weight:700;line-height:1.3;">
                Activate Your Account
              </h1>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              <p style="margin:0 0 16px;color:#1e293b;font-size:16px;line-height:1.6;">
                Welcome to <strong>LinkedIn AI Studio</strong>! You're one step away from creating and scheduling AI-powered LinkedIn posts.
              </p>
              <p style="margin:0 0 28px;color:#475569;font-size:15px;line-height:1.6;">
                Tap the button below to verify your email address and activate your account:
              </p>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center" style="padding:4px 0 28px;">
                    <a href="{activation_url}"
                       style="display:inline-block;background-color:#0a66c2;color:#ffffff;font-size:16px;font-weight:600;text-decoration:none;padding:14px 32px;border-radius:10px;box-shadow:0 4px 12px rgba(10,102,194,0.3);">
                      Activate Account
                    </a>
                  </td>
                </tr>
              </table>
              <div style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:14px 16px;margin-bottom:20px;">
                <p style="margin:0 0 6px;color:#64748b;font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;">
                  Or copy this link
                </p>
                <p style="margin:0;color:#0a66c2;font-size:12px;word-break:break-all;line-height:1.5;">
                  {activation_url}
                </p>
              </div>
              <p style="margin:0;color:#94a3b8;font-size:13px;line-height:1.5;text-align:center;">
                This activation link expires in <strong>24 hours</strong>. If you didn't create an account, you can safely ignore this email.
              </p>
            </td>
          </tr>
          <tr>
            <td style="background-color:#f8fafc;padding:18px 32px;border-top:1px solid #e2e8f0;text-align:center;">
              <p style="margin:0;color:#94a3b8;font-size:12px;">
                &copy; LinkedIn AI Studio &middot; Automated Content &amp; Growth
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
    send_email(to_email, subject, text_body=text_body, html_body=html_body)

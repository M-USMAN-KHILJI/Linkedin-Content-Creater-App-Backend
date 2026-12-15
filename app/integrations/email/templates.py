"""
HTML email templates. Colors/spacing are hardcoded to match the mobile app's
theme (see linkedinApp/src/constants/Display.js) since email clients cannot
import a shared stylesheet.
"""

_PRIMARY = "#0A78F2"
_PRIMARY_DARK = "#005EC4"
_PRIMARY_LIGHT = "#E6F0FD"
_BACKGROUND = "#F4F7FB"
_SURFACE = "#FFFFFF"
_TEXT_PRIMARY = "#111827"
_TEXT_SECONDARY = "#4B5563"
_MUTED_TEXT = "#64748B"
_BORDER = "#E2E8F0"


def render_password_reset_otp_html(code: str, expires_in_minutes: int) -> str:
    digits_html = "".join(
        f"""
        <td style="padding: 0 4px;">
          <div style="
            width: 40px; height: 48px; line-height: 48px;
            background-color: {_PRIMARY_LIGHT};
            border: 1px solid {_PRIMARY};
            border-radius: 8px;
            font-family: 'Courier New', Courier, monospace;
            font-size: 24px; font-weight: 700;
            color: {_PRIMARY_DARK};
            text-align: center;
          ">{digit}</div>
        </td>
        """
        for digit in code
    )

    return f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Your verification code</title>
</head>
<body style="margin:0; padding:0; background-color:{_BACKGROUND};
             font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
         style="background-color:{_BACKGROUND}; padding: 32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
               style="max-width: 480px; background-color:{_SURFACE};
                      border: 1px solid {_BORDER}; border-radius: 16px;
                      overflow: hidden;">

          <!-- Brand header -->
          <tr>
            <td style="background-color:{_PRIMARY}; padding: 28px 32px; text-align:center;">
              <span style="font-size: 15px; font-weight: 700; letter-spacing: 1px;
                           color: {_SURFACE}; text-transform: uppercase;">
                ✦ LinkedIn AI Studio
              </span>
            </td>
          </tr>

          <!-- Body -->
          <tr>
            <td style="padding: 36px 32px 28px;">
              <h1 style="margin: 0 0 8px; font-size: 20px; font-weight: 700;
                         color: {_TEXT_PRIMARY}; text-align:center;">
                Reset your password
              </h1>
              <p style="margin: 0 0 28px; font-size: 14px; line-height: 20px;
                        color: {_TEXT_SECONDARY}; text-align:center;">
                Enter this verification code in the app to continue resetting
                your password.
              </p>

              <table role="presentation" align="center" cellpadding="0" cellspacing="0">
                <tr>{digits_html}</tr>
              </table>

              <p style="margin: 28px 0 0; font-size: 13px; color: {_MUTED_TEXT};
                        text-align:center;">
                This code expires in {expires_in_minutes} minutes.
              </p>
            </td>
          </tr>

          <!-- Divider -->
          <tr>
            <td style="padding: 0 32px;">
              <div style="border-top: 1px solid {_BORDER};"></div>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding: 20px 32px 28px;">
              <p style="margin: 0; font-size: 12px; line-height: 18px;
                        color: {_MUTED_TEXT}; text-align:center;">
                If you didn't request a password reset, you can safely ignore
                this email &mdash; your password will not be changed.
              </p>
            </td>
          </tr>
        </table>

        <p style="margin: 20px 0 0; font-size: 11px; color: {_MUTED_TEXT};">
          LinkedIn AI Studio &middot; This is an automated message, please do not reply.
        </p>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def render_password_reset_otp_text(code: str, expires_in_minutes: int) -> str:
    return (
        f"Your LinkedIn AI Studio verification code is: {code}\n\n"
        f"This code expires in {expires_in_minutes} minutes. "
        "If you did not request a password reset, you can safely ignore this email."
    )

"""
Minimal outbound-email helper — currently used only for password-reset
links, kept generic enough to reuse for any future transactional email.

No third-party dependency: plain `smtplib` against whatever SMTP_HOST is
configured (works with SES, SendGrid, Postmark, Mailgun's SMTP endpoints,
or a real mail server). If SMTP_HOST is blank — the default — sending
"falls back" to printing the message to the backend's console instead of
raising, so password reset keeps working in dev/local without any mail
server set up, and so a superuser can still test the flow against a fresh
Docker deployment before wiring real SMTP credentials into .env.
"""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("tsheet.mailer")


def send_email(*, to_email: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    if not settings.SMTP_HOST:
        logger.warning(
            "SMTP_HOST is not configured — logging email instead of sending it. "
            "Set SMTP_HOST/SMTP_USER/SMTP_PASSWORD in .env to actually deliver mail."
        )
        print(
            "\n"
            "==================== [DEV MODE] EMAIL NOT SENT (no SMTP configured) ====================\n"
            f"To:      {to_email}\n"
            f"Subject: {subject}\n"
            "-----------------------------------------------------------------------------------------\n"
            f"{text_body}\n"
            "===========================================================================================\n"
        )
        return

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
    message["To"] = to_email
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
        if settings.SMTP_USE_TLS:
            smtp.starttls()
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(message)

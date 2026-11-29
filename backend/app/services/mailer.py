"""
Minimal outbound-email helper (password resets and notification emails).
Notification emails use the From identity an admin set in Notification Settings (per organization, with a
global default); see app/services/email_sender_service.py.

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
from email.utils import formataddr
from typing import Optional

from app.core.config import settings

logger = logging.getLogger("tsheet.mailer")


def _sender_for(to_email: str) -> dict:
    """The From identity for a notification: the recipient's organization's sender, else the global one, else the
    server's SMTP_FROM_*. Never raises - a lookup problem must not stop an email from going out."""
    try:
        from app.db.database import get_connection
        from app.services import email_sender_service
        with get_connection() as db:
            return email_sender_service.effective_for_recipient(db, to_email)
    except Exception:
        logger.exception("Couldn't look up the email sender; using the system sender.")
        return {"from_name": settings.SMTP_FROM_NAME, "from_email": settings.SMTP_FROM_EMAIL, "reply_to": None}


def send_email(
    *, to_email: str, subject: str, text_body: str, html_body: str | None = None,
    use_org_sender: bool = True, from_name: Optional[str] = None, from_email: Optional[str] = None, reply_to: Optional[str] = None,
) -> None:
    """use_org_sender=False keeps system mail (e.g. password resets) on the server's own sender."""
    if from_email:
        sender = {"from_name": from_name or settings.SMTP_FROM_NAME, "from_email": from_email, "reply_to": reply_to}
    elif use_org_sender:
        sender = _sender_for(to_email)
    else:
        sender = {"from_name": settings.SMTP_FROM_NAME, "from_email": settings.SMTP_FROM_EMAIL, "reply_to": None}
    if not settings.SMTP_HOST:
        logger.warning(
            "SMTP_HOST is not configured — logging email instead of sending it. "
            "Set SMTP_HOST/SMTP_USER/SMTP_PASSWORD in .env to actually deliver mail."
        )
        print(
            "\n"
            "==================== [DEV MODE] EMAIL NOT SENT (no SMTP configured) ====================\n"
            f"From:    {sender['from_name']} <{sender['from_email']}>\n"
            f"To:      {to_email}\n"
            f"Subject: {subject}\n"
            "-----------------------------------------------------------------------------------------\n"
            f"{text_body}\n"
            "===========================================================================================\n"
        )
        return

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((sender["from_name"], sender["from_email"]))
    if sender.get("reply_to"):
        message["Reply-To"] = sender["reply_to"]
    message["To"] = to_email
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    # Port 465 is "implicit SSL" (the connection is encrypted from the start); other ports use plain SMTP + STARTTLS.
    implicit_ssl = int(settings.SMTP_PORT) == 465
    smtp_cls = smtplib.SMTP_SSL if implicit_ssl else smtplib.SMTP
    with smtp_cls(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
        if settings.SMTP_USE_TLS and not implicit_ssl:
            smtp.starttls()
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(message)

"""Admin endpoints for the "From" identity of notification emails. An organization's admin edits their own
organization's sender; the superuser edits the global default or any one organization."""
import smtplib
import socket
from typing import Optional

from fastapi import APIRouter, Depends

from app.core.config import settings
from app.db.database import Database, get_db
from app.dependencies import is_superuser, require_admin
from app.gateway import input_guard
from app.gateway.errors import AppError, ForbiddenError, NotFoundError
from app.models.email_sender import EffectiveSender, EmailSenderIn, EmailSenderOut, TestEmailOut
from app.repositories import email_sender_repo as repo, organization_repo
from app.services import email_sender_service as svc, mailer, org_scope

router = APIRouter(prefix="/email-sender", tags=["email-sender"])


def _scope(db: Database, user: dict, scope: Optional[str]) -> tuple[str, str]:
    """(scope id, display name) this admin may work with."""
    if is_superuser(user):
        scope = scope or "global"
        if scope == "global":
            return "global", "All organizations (default)"
        org = organization_repo.get_organization(db, scope)
        if not org:
            raise NotFoundError("Organization not found.")
        return scope, org["name"]
    org_id = org_scope.scope_of(user)
    if not org_id:
        raise ForbiddenError("Only an organization's admin can change its email sender.")
    org = organization_repo.get_organization(db, org_id)
    return org_id, (org or {}).get("name", "")


def _out(db: Database, user: dict, scope: str, name: str) -> EmailSenderOut:
    row = repo.get(db, scope)
    eff = svc.effective_for_org(db, None if scope == "global" else scope)
    return EmailSenderOut(
        scope=scope, scope_name=name, customized=bool(row),
        from_name=(row or {}).get("from_name", ""), from_email=(row or {}).get("from_email", ""), reply_to=(row or {}).get("reply_to"),
        effective=EffectiveSender(**eff), can_change_scope=is_superuser(user), delivery_configured=bool(settings.SMTP_HOST),
    )


def _explain(e: Exception, from_email: str) -> str:
    """A plain-words reason for a failed send (never includes the server's reply, which can echo credentials)."""
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return ("The mail server refused the SMTP login: the username or password (SMTP_USER / SMTP_PASSWORD in the server's .env) is wrong, "
                "or your provider needs an app-specific password or SMTP access switched on. Fix the credentials and restart the backend; the From address isn't the problem.")
    if isinstance(e, (smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused)):
        return f"The mail server refused the message. Your provider may not allow sending as {from_email}; use an address on a domain it has verified."
    if isinstance(e, smtplib.SMTPNotSupportedError):
        return "The mail server doesn't support this connection type. Check SMTP_PORT and SMTP_USE_TLS (587 uses STARTTLS, 465 uses SSL)."
    if isinstance(e, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, ConnectionError, socket.gaierror, TimeoutError, socket.timeout)):
        return "Couldn't reach the mail server. Check SMTP_HOST and SMTP_PORT in the server's .env, and that the server allows outbound mail."
    return f"The test email couldn't be sent ({e.__class__.__name__}). Check the SMTP settings in the server's .env."


@router.get("", response_model=EmailSenderOut)
def get_sender(scope: Optional[str] = None, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    sc, name = _scope(db, user, scope)
    return _out(db, user, sc, name)


@router.put("", response_model=EmailSenderOut)
def save_sender(body: EmailSenderIn, scope: Optional[str] = None, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    sc, name = _scope(db, user, scope)
    try:
        from_name, from_email = svc.clean_name(body.from_name), svc.clean_email(body.from_email)
        reply_to = svc.clean_email(body.reply_to, "Reply-to address") if (body.reply_to or "").strip() else None
    except ValueError as e:
        raise AppError(str(e), code="INVALID_EMAIL_SENDER", status_code=400)
    for key, val in (("from_name", from_name), ("from_email", from_email), ("reply_to", reply_to or "")):
        problem = input_guard.check_text(key, val)
        if problem:
            raise AppError(problem, code="INVALID_EMAIL_SENDER", status_code=400)
    repo.save(db, sc, from_name, from_email, reply_to, user.get("id"))
    return _out(db, user, sc, name)


@router.delete("", response_model=EmailSenderOut)
def reset_sender(scope: Optional[str] = None, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Back to the default: an organization follows the global sender again; the global one falls back to the server's."""
    sc, name = _scope(db, user, scope)
    repo.delete(db, sc)
    return _out(db, user, sc, name)


@router.post("/test", response_model=TestEmailOut)
def send_test(scope: Optional[str] = None, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Email the signed-in admin from this scope's sender, so a misconfigured sender is found before people rely on it."""
    sc, _ = _scope(db, user, scope)
    eff = svc.effective_for_org(db, None if sc == "global" else sc)
    try:
        mailer.send_email(
            to_email=user["email"], subject=f"Test email from {eff['from_name']}",
            text_body=f"This is a test of your notification email sender.\n\nFrom: {eff['from_name']} <{eff['from_email']}>\n\nIf you can read this, emails sent as this sender can be delivered.",
            from_name=eff["from_name"], from_email=eff["from_email"], reply_to=eff["reply_to"], use_org_sender=False,
        )
    except Exception as e:
        raise AppError(_explain(e, eff["from_email"]), code="EMAIL_SEND_FAILED", status_code=502)
    return TestEmailOut(sent_to=user["email"], delivered=bool(settings.SMTP_HOST))

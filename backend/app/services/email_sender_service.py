"""Which "From" identity a notification email uses: the recipient's organization's sender, else the global one,
else the server's SMTP_FROM_* settings. Also validates what an admin types, so nothing can inject mail headers."""
import re
from typing import Optional

from app.core.config import settings
from app.db.database import Database
from app.repositories import email_sender_repo as repo

_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def clean_name(v: str) -> str:
    if _CONTROL.search(v or ""):
        raise ValueError("The From name can't contain line breaks or control characters.")
    v = " ".join((v or "").split())
    if not v:
        raise ValueError("Enter a From name (for example your company name).")
    if len(v) > 100:
        raise ValueError("The From name must be 100 characters or fewer.")
    if _CONTROL.search(v) or re.search(r'[<>"]', v):
        raise ValueError('The From name can\'t contain < > or quotes.')
    return v


def clean_email(v: str, label: str = "From address") -> str:
    v = (v or "").strip()
    if not v:
        raise ValueError(f"Enter a {label}.")
    if len(v) > 254 or _CONTROL.search(v) or not _EMAIL.match(v):
        raise ValueError(f"Enter a valid {label} (name@company.com).")
    return v


def system_sender() -> dict:
    return {"from_name": settings.SMTP_FROM_NAME, "from_email": settings.SMTP_FROM_EMAIL, "reply_to": None, "source": "system"}


def effective_for_org(db: Database, organization_id: Optional[str]) -> dict:
    """Organization's own sender -> global sender -> system."""
    for scope, source in ((organization_id, "organization"), ("global", "global")):
        if not scope:
            continue
        row = repo.get(db, scope)
        if row:
            return {"from_name": row["from_name"], "from_email": row["from_email"], "reply_to": row.get("reply_to") or None, "source": source}
    return system_sender()


def effective_for_recipient(db: Database, to_email: str) -> dict:
    """The sender for an email going to this address: its user's organization decides."""
    u = db.fetch_one("SELECT organization_id FROM users WHERE LOWER(email) = LOWER(?)", ((to_email or "").strip(),))
    return effective_for_org(db, (u or {}).get("organization_id"))

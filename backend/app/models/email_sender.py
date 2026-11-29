"""The "From" identity of notification emails, per organization (with a global default)."""
from typing import Optional

from pydantic import BaseModel


class EmailSenderIn(BaseModel):
    from_name: str
    from_email: str
    reply_to: Optional[str] = None


class EffectiveSender(BaseModel):
    from_name: str
    from_email: str
    reply_to: Optional[str] = None
    # Where the sender came from: "organization", "global" or "system" (the server's SMTP_FROM_* settings).
    source: str


class EmailSenderOut(BaseModel):
    scope: str                 # "global" or an organization id
    scope_name: str
    customized: bool           # this scope has its own sender
    from_name: str             # what is saved for this scope ("" when not customized)
    from_email: str
    reply_to: Optional[str] = None
    effective: EffectiveSender  # what emails for this scope will actually use
    can_change_scope: bool
    delivery_configured: bool  # SMTP_HOST is set; otherwise emails are only logged


class TestEmailOut(BaseModel):
    sent_to: str
    delivered: bool            # False = SMTP isn't configured, so the message was only logged

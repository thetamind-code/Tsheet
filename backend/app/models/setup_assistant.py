"""Request/response models for the setup assistant (chat that builds a project, its positions, bill codes, approvers and assignments)."""
from typing import Any, Optional

from pydantic import BaseModel, Field


class SetupContext(BaseModel):
    """What the browser already loaded from the normal APIs, so the assistant can match names to records.
    Nothing here is trusted for permissions: every record is created through the normal endpoints."""
    projects: list[dict[str, Any]] = Field(default_factory=list, max_length=500)       # id, name, start_date, end_date
    positions: list[dict[str, Any]] = Field(default_factory=list, max_length=500)      # id, name
    bill_codes: list[dict[str, Any]] = Field(default_factory=list, max_length=1000)    # id, code, description (unassigned, active)
    users: list[dict[str, Any]] = Field(default_factory=list, max_length=3000)         # id, full_name, email, role
    organizations: list[dict[str, Any]] = Field(default_factory=list, max_length=500)  # id, name (superuser only)


class SetupEvent(BaseModel):
    """What happened to the proposal the assistant showed: it was created, cancelled, or failed."""
    type: str = Field(pattern="^(created|cancelled|failed)$")
    kind: Optional[str] = None
    result: Optional[Any] = None
    request_body: Optional[Any] = None  # the body that was actually sent (the user may have edited the proposal)
    error: Optional[str] = None


class SetupTurnIn(BaseModel):
    message: str = Field(default="", max_length=2000)
    state: Optional[dict[str, Any]] = None
    event: Optional[SetupEvent] = None
    context: SetupContext = Field(default_factory=SetupContext)


class SetupProposal(BaseModel):
    kind: str
    title: str
    summary: list[list[str]]
    fields: list[dict[str, Any]] = []  # editable inputs shown on the card: key, label, type, value, required, target, options
    request: dict[str, Any]  # {"method": "POST", "path": "/projects", "body": {...}} - run by the browser as the signed-in user


class SetupTurnOut(BaseModel):
    reply: str
    state: dict[str, Any]
    proposal: Optional[SetupProposal] = None
    execute: bool = False  # the user typed "yes": the browser should run the proposal now
    quick_replies: list[str] = []
    engine: str = "rules"  # "ai" when the language model read the answer
    finished: bool = False

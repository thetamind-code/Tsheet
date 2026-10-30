"""Pydantic models for approval delegation."""
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

DelegationMode = Literal["person", "ai"]
DelegationStatus = Literal["upcoming", "active", "expired", "revoked"]


class AiRules(BaseModel):
    """What the AI agent checks before approving. Anything that fails leaves the timesheet Pending for the manager."""
    require_hours: bool = True  # must have some hours logged
    max_day_hours: Optional[float] = Field(12, gt=0, le=24)  # None = no daily limit
    max_week_hours: Optional[float] = Field(60, gt=0, le=168)  # None = no weekly limit
    within_assignment: bool = True  # every entry inside the employee's project assignment


class DelegationCreate(BaseModel):
    mode: DelegationMode
    # Required for mode "person": the email of the colleague who will approve.
    delegate_email: Optional[str] = None
    start_date: date
    end_date: date
    # Only used for mode "ai"; omitted = the defaults.
    ai_rules: Optional[AiRules] = None


class DelegationOut(BaseModel):
    id: str
    manager_id: str
    manager_name: str
    mode: DelegationMode
    delegate_id: Optional[str] = None
    delegate_name: Optional[str] = None
    delegate_email: Optional[str] = None
    start_date: date
    end_date: date
    ai_rules: Optional[AiRules] = None
    status: DelegationStatus
    created_at: datetime


class AiHeld(BaseModel):
    timesheet_id: str
    employee: str
    week_start_date: date
    reasons: list[str]


class AiRunOut(BaseModel):
    approved: int
    held: list[AiHeld]

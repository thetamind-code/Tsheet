"""Pydantic models for free trials: the public request form, the superuser's trial settings, and approve/reject."""
import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
MAX_DAYS = 90


class TrialRequestCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    company: str = Field(min_length=2, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=40)
    team_size: int = Field(default=1, ge=1, le=100000)
    message: Optional[str] = Field(default=None, max_length=500)
    # Honeypot: real people never see this field, bots fill it in.
    website: Optional[str] = Field(default=None, max_length=200)

    @field_validator("full_name", "company")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Enter at least 2 characters.")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL.match(v):
            raise ValueError("Enter a valid email address.")
        return v


class TrialPublicOut(BaseModel):
    message: str


class TrialConfigOut(BaseModel):
    enabled: bool


class TrialSettings(BaseModel):
    enabled: bool = True
    allowed_days: list[int] = [5, 7, 14]
    default_days: int = 7
    plan_key: Optional[str] = None  # None = the first plan
    default_seats: int = Field(default=5, ge=1, le=1000)
    max_seats: int = Field(default=25, ge=1, le=1000)
    # Give every new trial a ready-made sample project, bill codes, positions, a manager, an employee and two tasks.
    sample_data: bool = True

    @field_validator("allowed_days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        days = sorted(set(int(d) for d in v))
        if not days:
            raise ValueError("Add at least one trial length.")
        if len(days) > 6:
            raise ValueError("At most 6 trial lengths.")
        if days[0] < 1 or days[-1] > MAX_DAYS:
            raise ValueError(f"Trial lengths must be between 1 and {MAX_DAYS} days.")
        return days

    def normalised(self) -> "TrialSettings":
        data = self.model_dump()
        if data["default_days"] not in data["allowed_days"]:
            data["default_days"] = data["allowed_days"][0]
        data["max_seats"] = max(data["max_seats"], 1)
        data["default_seats"] = min(data["default_seats"], data["max_seats"])
        data["plan_key"] = (data["plan_key"] or "").strip() or None
        return TrialSettings(**data)


class TrialApprove(BaseModel):
    days: int = Field(ge=1, le=MAX_DAYS)
    seats: int = Field(ge=1, le=1000)
    plan_key: Optional[str] = Field(default=None, max_length=50)


class TrialReject(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=300)


class TrialPlanOut(BaseModel):
    key: str
    name: str


class TrialRequestOut(BaseModel):
    id: str
    full_name: str
    email: str
    company: str
    phone: Optional[str] = None
    team_size: int
    message: Optional[str] = None
    status: str  # pending | approved | rejected
    state: str  # pending | rejected | active | expired  (what the screen shows)
    requested_at: datetime
    decided_at: Optional[datetime] = None
    decided_by_name: Optional[str] = None
    reject_reason: Optional[str] = None
    trial_days: Optional[int] = None
    seats: Optional[int] = None
    expires_on: Optional[str] = None
    days_left: Optional[int] = None
    organization_id: Optional[str] = None
    organization_name: Optional[str] = None


class TrialApprovedOut(BaseModel):
    request: TrialRequestOut
    email_sent: bool
    # Only filled when the welcome email couldn't be sent, so the superuser can pass it on by hand.
    setup_link: Optional[str] = None
    # What was set up for the demo (None when sample data is switched off), or why it couldn't be.
    sample_data: Optional[str] = None
    sample_data_ok: Optional[bool] = None

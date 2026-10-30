from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

LeaveType = Literal["annual", "sick", "casual", "comp", "unpaid"]
DayPart = Literal["full", "first", "second"]


class LeaveIn(BaseModel):
    leave_type: LeaveType
    from_date: date
    to_date: date
    day_part: DayPart = "full"
    reason: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _check(self):
        if self.to_date < self.from_date:
            raise ValueError("End date is before the start date")
        if self.from_date != self.to_date and self.day_part != "full":
            raise ValueError("Half days apply to a single date only")
        if self.reason is not None:
            self.reason = self.reason.strip() or None
        return self


class LeaveOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    leave_type: LeaveType
    from_date: date
    to_date: date
    day_part: DayPart
    days: float
    reason: str | None = None
    source: str
    status: str = "approved"
    review_note: str | None = None
    reviewed_by_name: str | None = None


class LeaveRequestOut(LeaveOut):
    """A leave as an approver sees it: who asked, and whether this approver may decide it."""
    user_id: str
    user_name: str
    user_email: str | None = None
    organization_name: str | None = None
    can_decide: bool = True


class LeaveDecision(BaseModel):
    note: str | None = Field(default=None, max_length=255)


class BalanceItem(BaseModel):
    leave_type: LeaveType
    label: str
    used: float
    quota: float | None


class ImportRow(BaseModel):
    row: int
    from_date: date | None = None
    to_date: date | None = None
    leave_type: LeaveType | None = None
    day_part: DayPart | None = None
    days: float | None = None
    reason: str | None = None
    error: str | None = None


class ImportPreview(BaseModel):
    rows: list[ImportRow]
    ready: int
    problems: int
    days: float


class ImportResult(BaseModel):
    imported: int
    skipped: int
    days: float

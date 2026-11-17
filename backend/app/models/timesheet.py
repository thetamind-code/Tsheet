from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

TimesheetStatus = Literal["draft", "submitted", "approved", "rejected"]


class EntryIn(BaseModel):
    project_id: str
    task_id: Optional[str] = None  # a task of the project (task_name is then filled from it)
    task_name: Optional[str] = None
    entry_date: date
    hours: float = Field(ge=0, le=24)
    is_overtime: bool = False  # logged on the project's overtime bill code


class EntryOut(BaseModel):
    id: str
    project_id: str
    project_name: Optional[str] = None
    task_id: Optional[str] = None
    task_name: Optional[str] = None
    entry_date: date
    hours: float
    is_overtime: bool = False


class TimesheetUpsert(BaseModel):
    """Full replace of a draft timesheet's entries (used by Save Draft)."""
    week_start_date: date
    entries: list[EntryIn] = []
    employee_comment: Optional[str] = None


class TimesheetOut(BaseModel):
    id: str
    user_id: str
    user_name: Optional[str] = None
    week_start_date: date
    week_end_date: date
    status: TimesheetStatus
    total_hours: float = 0
    submitted_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    reviewed_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    manager_comment: Optional[str] = None
    employee_comment: Optional[str] = None
    entries: list[EntryOut] = []
    # True when the viewer may reopen this approved timesheet (they sit above the employee's manager).
    can_reopen: bool = False
    # Set when this person is only seeing it because that manager delegated their approvals.
    delegated_for: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ReviewDecision(BaseModel):
    comment: Optional[str] = None


class RejectDecision(BaseModel):
    reason: str = Field(min_length=1)

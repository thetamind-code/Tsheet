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


ApprovalStepStatus = Literal["pending", "approved", "skipped", "rejected", "cancelled"]


class ApprovalStepOut(BaseModel):
    """One level of one project's approval chain on a submitted timesheet. project_id None = the employee's reporting
    manager, who approves the projects that have no approvers of their own."""
    id: str
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    level: int
    status: ApprovalStepStatus
    approver_ids: list[str] = []
    approvers: list[str] = []  # names
    acted_by: Optional[str] = None
    acted_by_name: Optional[str] = None
    acted_at: Optional[datetime] = None
    comment: Optional[str] = None
    is_current: bool = False  # this is the level the project's hours are waiting on right now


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
    # Per-project approval progress (empty when the reporting manager approves the whole timesheet as before).
    approval_steps: list[ApprovalStepOut] = []
    # For a timesheet that goes through project approvers: whether the viewer can approve/reject it right now (None otherwise).
    can_review: Optional[bool] = None
    # Who the timesheet is waiting on, e.g. "Website · Level 2: Priya, Sam".
    awaiting: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ReviewDecision(BaseModel):
    comment: Optional[str] = None
    # Approve only this project's hours (default: every project the reviewer is the current approver of).
    project_id: Optional[str] = None


class RejectDecision(BaseModel):
    reason: str = Field(min_length=1)
    project_id: Optional[str] = None

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

Health = Literal["none", "on_track", "warning", "over"]


class BudgetIn(BaseModel):
    """Either or both may be set. Send null to clear one."""
    budget_hours: Optional[float] = Field(default=None, ge=0, le=10_000_000)
    budget_amount: Optional[float] = Field(default=None, ge=0, le=9_999_999_999)
    alert_pct: float = Field(default=80, gt=0, le=100)


class TaskBudgetRow(BaseModel):
    task_id: Optional[str] = None  # None = hours logged on the project with no task
    name: str
    is_milestone: bool = False
    status: Optional[str] = None
    owner_name: Optional[str] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[float] = None
    logged_hours: float = 0
    used_pct: Optional[float] = None  # logged / estimate; None without an estimate
    over_estimate: bool = False


class WeekPoint(BaseModel):
    week_start: date
    hours: float
    cumulative_hours: float
    amount: float
    cumulative_amount: float


class BudgetOut(BaseModel):
    project_id: str
    project_name: str
    client_name: Optional[str] = None
    status: str
    manager_name: Optional[str] = None
    currency: str = "INR"
    billing_model: str = "time_material"
    contract_value: Optional[float] = None  # the fixed price, for fixed-price projects

    # The budget
    budget_hours: Optional[float] = None
    budget_amount: Optional[float] = None
    alert_pct: float = 80

    # Actuals. "Logged" = approved + waiting for approval; drafts are shown but not counted.
    approved_hours: float = 0
    pending_hours: float = 0
    draft_hours: float = 0
    logged_hours: float = 0
    logged_amount: float = 0  # billable logged hours at their bill rates
    non_billable_hours: float = 0
    unrated_hours: float = 0  # logged on days no assignment covers, so no rate

    # Billed: billing runs that are ready for / sent to invoicing
    billed_hours: float = 0
    billed_amount: float = 0

    # Budget vs actual
    hours_used_pct: Optional[float] = None
    amount_used_pct: Optional[float] = None
    billed_pct: Optional[float] = None  # billed amount vs the money budget
    remaining_hours: Optional[float] = None
    remaining_amount: Optional[float] = None
    health: Health = "none"

    tasks: list[TaskBudgetRow] = []
    weeks: list[WeekPoint] = []


class BudgetSummaryRow(BaseModel):
    project_id: str
    project_name: str
    client_name: Optional[str] = None
    status: str
    manager_name: Optional[str] = None
    currency: str = "INR"
    budget_hours: Optional[float] = None
    budget_amount: Optional[float] = None
    logged_hours: float = 0
    logged_amount: float = 0
    billed_amount: float = 0
    hours_used_pct: Optional[float] = None
    amount_used_pct: Optional[float] = None
    health: Health = "none"

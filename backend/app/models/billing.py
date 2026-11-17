"""Pydantic models for billing (project billing model, billing runs and lines)."""
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

BillingModel = Literal["time_material", "fixed_price"]
RunStatus = Literal["draft", "ready", "invoiced"]
LineKind = Literal["effort", "fixed", "expense", "adjustment"]


class BillingSettingsIn(BaseModel):
    billing_model: BillingModel = "time_material"
    fixed_price: Optional[float] = Field(default=None, ge=0, le=9_999_999_999)  # the contract value
    budgeted_cost: Optional[float] = Field(default=None, ge=0, le=9_999_999_999)
    currency: str = Field(default="INR", min_length=3, max_length=3)


class BillingProjectOut(BaseModel):
    project_id: str
    project_name: str
    client_name: Optional[str] = None
    status: str
    manager_name: Optional[str] = None
    billing_model: BillingModel = "time_material"
    fixed_price: Optional[float] = None
    budgeted_cost: Optional[float] = None
    currency: str = "INR"
    billed_to_date: float = 0  # total of runs already marked ready/invoiced


class RunCreate(BaseModel):
    project_id: str
    period_start: date
    period_end: date
    notes: Optional[str] = Field(default=None, max_length=2000)


class RunUpdate(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=2000)
    invoice_ref: Optional[str] = Field(default=None, max_length=100)


class LineIn(BaseModel):
    """An extra cost item. `expense`: cost + optional markup. `adjustment`: a
    signed amount (negative = discount). `fixed`: the fixed-price amount for the run."""
    kind: Literal["fixed", "expense", "adjustment"]
    description: str = Field(min_length=1, max_length=500)
    line_date: Optional[date] = None
    cost: Optional[float] = Field(default=None, ge=0, le=9_999_999_999)
    markup_pct: Optional[float] = Field(default=None, ge=0, le=1000)
    amount: Optional[float] = Field(default=None, ge=-9_999_999_999, le=9_999_999_999)


class LineOut(BaseModel):
    id: str
    kind: LineKind
    description: str
    line_date: Optional[date] = None
    user_name: Optional[str] = None
    bill_code: Optional[str] = None
    hours: Optional[float] = None
    rate: Optional[float] = None
    cost: Optional[float] = None
    markup_pct: Optional[float] = None
    amount: float
    is_overtime: bool = False  # an overtime effort line (hours worked as overtime, billed at the overtime rate)


class RunTotals(BaseModel):
    effort_value: float  # approved hours x project rates
    effort_billed: float  # = effort_value on Time & Material; 0 on Fixed Price (shown for reference)
    fixed: float
    expenses: float
    adjustments: float
    total: float
    overtime_hours: float = 0  # of the effort hours, those worked as overtime
    overtime_amount: float = 0  # ...and what they are worth


class RunWarnings(BaseModel):
    pending_hours: float  # submitted but not yet approved, inside the period
    unrated_hours: float  # approved, but no project assignment/rate covers them
    non_billable_hours: float  # approved, on a non-billable bill code


class RunSummary(BaseModel):
    id: str
    project_id: str
    project_name: str
    client_name: Optional[str] = None
    period_start: date
    period_end: date
    billing_model: BillingModel
    currency: str
    status: RunStatus
    invoice_ref: Optional[str] = None
    total: float
    created_at: datetime


class FixedFinancials(BaseModel):
    """Fixed Price project metrics, to date (every billing run up to and including this one)."""
    contract_value: float  # agreed revenue from the client
    budgeted_cost: Optional[float] = None  # planned cost of delivery (None = not set)
    actual_effort_cost: float  # approved hours x rates
    actual_extra_cost: float  # expenses + adjustments
    actual_cost: float  # effort + extra
    cost_variance: Optional[float] = None  # budgeted - actual (negative = over budget)
    profit_loss: float  # contract value - actual cost
    margin_pct: Optional[float] = None  # (contract - actual) / contract x 100
    billed_to_date: float  # fixed-price amounts billed up to and including this run


class RunDetail(RunSummary):
    notes: Optional[str] = None
    lines: list[LineOut]
    totals: RunTotals
    warnings: RunWarnings
    fixed_price: Optional[float] = None
    fixed_billed_elsewhere: float = 0  # fixed-price amounts on this project's other runs
    financials: Optional[FixedFinancials] = None  # Fixed Price runs only
    invoice_id: Optional[str] = None  # the invoice created from this run (if any)

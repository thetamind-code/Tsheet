"""Pydantic models for invoicing."""
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

InvoiceStatus = Literal["issued", "paid", "void"]


class InvoiceCreate(BaseModel):
    run_id: str
    bill_to_name: str = Field(min_length=1, max_length=200)
    bill_to_address: Optional[str] = Field(default=None, max_length=1000)
    issue_date: date
    due_date: date
    tax_pct: float = Field(default=0, ge=0, le=100)
    notes: Optional[str] = Field(default=None, max_length=2000)


class InvoiceItemOut(BaseModel):
    id: str
    kind: str
    description: str
    quantity: float
    unit: Optional[str] = None
    unit_price: float
    amount: float


class InvoiceSummary(BaseModel):
    id: str
    invoice_number: str
    project_id: str
    project_name: str
    project_code: Optional[str] = None
    bill_to_name: str
    issue_date: date
    due_date: date
    currency: str
    status: InvoiceStatus
    overdue: bool = False
    total: float
    paid_at: Optional[date] = None
    created_at: datetime


class InvoiceDetail(InvoiceSummary):
    run_id: str
    period_start: date
    period_end: date
    billing_model: str
    issuer_name: Optional[str] = None
    bill_to_address: Optional[str] = None
    tax_pct: float
    subtotal: float
    tax_amount: float
    notes: Optional[str] = None
    items: list[InvoiceItemOut]


class MarkPaid(BaseModel):
    paid_date: Optional[date] = None

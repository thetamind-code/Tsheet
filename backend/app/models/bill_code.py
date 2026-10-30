"""Pydantic models for bill codes — superuser-maintained master data."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


BillType = Literal["billable", "non_billable"]


class BillCodeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    description: Optional[str] = Field(default=None, max_length=500)
    is_active: bool = True
    bill_type: BillType = "billable"
    organization_id: Optional[str] = None  # superuser only; an org admin's codes always get their own organization


class BillCodeUpdate(BaseModel):
    code: Optional[str] = Field(default=None, min_length=1, max_length=50)
    description: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = None
    bill_type: Optional[BillType] = None
    organization_id: Optional[str] = None  # superuser only


class BillCodeOut(BaseModel):
    id: str
    code: str
    description: Optional[str] = None
    is_active: bool
    bill_type: BillType = "billable"
    organization_id: Optional[str] = None
    organization_name: Optional[str] = None
    # The project this code is assigned to (None = not assigned to a project yet).
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

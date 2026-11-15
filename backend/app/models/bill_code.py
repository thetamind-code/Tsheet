"""Pydantic models for bill codes — superuser-maintained master data."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


BillType = Literal["billable", "non_billable"]


def _needs_text(v: Optional[str]) -> Optional[str]:
    if v is not None and not v.strip():
        raise ValueError("Description is required.")
    return v.strip() if v is not None else v


class BillCodeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    description: str = Field(max_length=500)  # required: say what the code is for
    is_active: bool = True
    bill_type: BillType = "billable"
    organization_id: Optional[str] = None  # superuser only; an org admin's codes always get their own organization
    # Optionally map the new code to a project right away (a manager: one of their own projects).
    project_id: Optional[str] = None
    bill_rate: float = Field(default=0, ge=0, le=9_999_999)  # the project-specific rate when project_id is given

    _check_description = field_validator("description")(_needs_text)


class BillCodeUpdate(BaseModel):
    code: Optional[str] = Field(default=None, min_length=1, max_length=50)
    description: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = None
    bill_type: Optional[BillType] = None
    organization_id: Optional[str] = None  # superuser only
    # Map to a project (or null = take it off its project); only acted on when the field is sent.
    project_id: Optional[str] = None
    bill_rate: Optional[float] = Field(default=None, ge=0, le=9_999_999)

    _check_description = field_validator("description")(_needs_text)  # may be left out, but not blanked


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
    bill_rate: Optional[float] = None  # the rate on that project (None while not on a project)
    created_at: datetime
    updated_at: datetime

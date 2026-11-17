"""Pydantic models for organizations — superuser-maintained master data that
projects belong to (and that the User Hierarchy can be filtered by)."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    code: Optional[str] = Field(default=None, max_length=12)  # blank = made from the name
    description: Optional[str] = Field(default=None, max_length=500)
    is_active: bool = True


class OrganizationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    code: Optional[str] = Field(default=None, max_length=12)
    description: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = None


class OrganizationOut(BaseModel):
    id: str
    name: str
    code: Optional[str] = None
    description: Optional[str] = None
    is_active: bool
    project_count: int = 0
    created_at: datetime
    updated_at: datetime

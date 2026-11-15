"""
Pydantic models for custom roles.

A custom role is a named label a superuser defines (e.g. "Team Lead",
"Contractor") together with the access level it carries — `base_role`,
"employee", "manager" or "admin". Assigning a custom role to a user sets the
user's real access role (users.role) to that base_role, so nothing about
authorization changes: the custom role is the label, base_role is what the
app actually enforces.

"Superuser" can never be created or assigned through this feature: it is not
a valid base_role, the flag is never touched here, and reserved names are
rejected in app/services/role_service.py. "admin" access is allowed, but only
a superuser may create or hand out an admin-access role.
"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

BaseRole = Literal["employee", "manager", "admin"]


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    position_code: Optional[str] = Field(default=None, max_length=40)  # blank = auto-generated (POS-0001)
    description: Optional[str] = Field(default=None, max_length=500)
    base_role: BaseRole = "employee"
    organization_id: Optional[str] = None  # superuser only; an org admin's roles always get their own organization


class RoleOrganizationSet(BaseModel):
    """Superuser: move a role to an organization (null = back to unassigned, superuser-only)."""
    organization_id: Optional[str] = None


class RoleOut(BaseModel):
    id: str
    name: str
    position_code: Optional[str] = None
    description: Optional[str] = None
    base_role: BaseRole
    organization_id: Optional[str] = None
    organization_name: Optional[str] = None
    user_count: int = 0
    created_at: datetime
    updated_at: datetime


class RoleAssign(BaseModel):
    """role_id null clears the user's custom role (their access level stays as-is)."""
    role_id: Optional[str] = None


class RoleImportRowResult(BaseModel):
    row: int
    name: Optional[str] = None
    base_role: Optional[str] = None
    status: Literal["created", "failed"]
    error: Optional[str] = None


class RoleImportOut(BaseModel):
    created: int
    failed: int
    results: list[RoleImportRowResult]

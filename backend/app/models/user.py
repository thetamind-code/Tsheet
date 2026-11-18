from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.password_policy import validate_password_strength

Role = Literal["employee", "manager", "admin"]

# Roles a superuser can promote/demote a user between. Deliberately excludes
# "admin" — this endpoint is for the manager/employee toggle described in
# the Superuser landing page, not an account-role escalation path.
PromotableRole = Literal["employee", "manager"]

# Access levels the Assign Role page can set on an existing account. "admin" is
# included (Employee → Admin promotion) but only a superuser may grant or
# revoke it; the superuser account itself can never be changed.
AssignableRole = Literal["employee", "manager", "admin"]


class UserOut(BaseModel):
    id: str
    email: EmailStr
    full_name: str
    role: Role
    manager_id: Optional[str] = None
    is_superuser: bool = False
    role_id: Optional[str] = None  # custom role label, if any — see app/models/role.py
    organization_id: Optional[str] = None  # the one organization an Admin is tied to (set by the superuser)
    is_active: bool = True
    # Removed = can't sign in, seat released, listed under "Removed users". Archived = removed and queued
    # for the data-purging job (purge_status "pending" until that job has run).
    removed_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None
    purge_status: Optional[str] = None
    auth_provider: Literal["local", "google", "microsoft", "apple"]
    created_at: datetime
    updated_at: datetime


class UserUpdate(BaseModel):
    full_name: Optional[str] = None


class AdminUserUpdate(BaseModel):
    """An admin editing someone else's profile details."""
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    email: Optional[EmailStr] = None


class AssignManager(BaseModel):
    """None unassigns — the user goes back to having no manager."""
    manager_id: Optional[str] = None


class AssignOrganization(BaseModel):
    """None clears it — the Admin then has no organization to manage."""
    organization_id: Optional[str] = None


class UserRoleUpdate(BaseModel):
    """Change an account's access level: employee, manager or admin."""
    role: AssignableRole


class ChangePassword(BaseModel):
    current_password: str
    new_password: str = Field(min_length=1)

    @field_validator("new_password")
    @classmethod
    def _strong_password(cls, v: str) -> str:
        return validate_password_strength(v)


class ActiveIn(BaseModel):
    is_active: bool


class AdminPasswordReset(BaseModel):
    """Superuser resetting someone's password. Leave `new_password` empty to have the server generate one."""
    new_password: str | None = None

    @field_validator("new_password")
    @classmethod
    def _strong(cls, v):
        v = (v or "").strip()
        return validate_password_strength(v) if v else None


class PasswordResetOut(BaseModel):
    message: str
    temporary_password: str | None = None  # shown once, only when the server generated it


class UserCreate(BaseModel):
    """Superuser creating a single account. `password` is optional — left
    blank, the server generates a strong temporary one and returns it once
    in the response (see UserCreatedOut), since there's no email-invite flow
    to deliver it any other way."""
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    role: AssignableRole = "employee"   # "admin" is accepted only from the superuser (checked in the router)
    manager_id: Optional[str] = None
    # Superuser creating an Admin: the one organization that Admin manages.
    organization_id: Optional[str] = None
    password: Optional[str] = None
    # Also give the new person a license seat right away (only if a valid license with a free seat exists).
    assign_license: bool = False

    @field_validator("password")
    @classmethod
    def _strong_password(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        return validate_password_strength(v)


class UserCreatedOut(BaseModel):
    user: UserOut
    # Only set when the server generated the password; shown once, never stored in plain text.
    temporary_password: Optional[str] = None
    # Only filled when a seat was asked for: whether it was assigned, and a human-readable outcome.
    license_assigned: Optional[bool] = None
    license_message: Optional[str] = None


class UserImportRowResult(BaseModel):
    row: int  # 1-based spreadsheet row number (header is row 1)
    full_name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    status: Literal["created", "failed"]
    error: Optional[str] = None
    temporary_password: Optional[str] = None
    license_assigned: Optional[bool] = None
    license_message: Optional[str] = None


class UserImportOut(BaseModel):
    created: int
    failed: int
    results: list[UserImportRowResult]

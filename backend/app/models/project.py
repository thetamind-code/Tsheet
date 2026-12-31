from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

ProjectStatus = Literal["active", "completed", "archived"]


class ProjectBillCodeIn(BaseModel):
    """One bill code attached to a project, with this project's rate for it."""
    bill_code_id: str
    bill_rate: float = Field(ge=0, le=9_999_999)
    # Optional project role this bill code is mapped to on this project; an
    # assignment in that role automatically picks up this bill code and rate.
    role_id: Optional[str] = None
    # Overtime on this line: when enabled, overtime hours are billed at `overtime_percent` % of bill_rate.
    overtime_enabled: bool = False
    overtime_percent: Optional[float] = Field(default=None, ge=0, le=1000)


class ProjectBillCodeOut(BaseModel):
    bill_code_id: str
    code: str
    description: Optional[str] = None
    is_active: bool
    bill_type: str = "billable"
    bill_rate: float
    role_id: Optional[str] = None
    role_name: Optional[str] = None
    overtime_enabled: bool = False
    overtime_percent: Optional[float] = None
    overtime_rate: Optional[float] = None  # bill_rate x overtime_percent / 100


class ProjectBillCodesSet(BaseModel):
    """Replaces a project's whole set of bill codes."""
    bill_codes: list[ProjectBillCodeIn] = []


class ProjectCreate(BaseModel):
    name: str
    project_code: Optional[str] = Field(default=None, max_length=40)  # blank = auto-generated (PRJ-0001)
    client_name: Optional[str] = None
    manager_id: Optional[str] = None
    organization_id: Optional[str] = None  # superuser only
    status: ProjectStatus = "active"
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    bill_hours: float = Field(default=8, gt=0, le=24)  # billable hours per day, e.g. 8 or 9
    member_ids: list[str] = []
    bill_codes: list[ProjectBillCodeIn] = []  # superuser only


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    project_code: Optional[str] = Field(default=None, max_length=40)
    client_name: Optional[str] = None
    manager_id: Optional[str] = None
    organization_id: Optional[str] = None  # superuser only
    status: Optional[ProjectStatus] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    bill_hours: Optional[float] = Field(default=None, gt=0, le=24)


class ProjectOut(BaseModel):
    id: str
    project_code: Optional[str] = None
    name: str
    client_name: Optional[str] = None
    manager_id: Optional[str] = None
    manager_name: Optional[str] = None
    organization_id: Optional[str] = None
    organization_name: Optional[str] = None
    status: ProjectStatus
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    bill_hours: float = 8
    total_hours: float = 0
    created_at: datetime
    updated_at: datetime


class ProjectImportRowResult(BaseModel):
    row: int
    name: Optional[str] = None
    status: Literal["created", "updated", "failed", "skipped"]
    error: Optional[str] = None
    bill_codes_added: int = 0
    bill_codes_created: int = 0  # of those, bill codes that didn't exist and were created
    # Bill-code rows that were skipped. The project itself is still created.
    warnings: list[str] = []


class ProjectImportOut(BaseModel):
    target: str = "projects"  # what was imported: "projects" or "tasks" (a task import reuses this report shape)
    created: int
    updated: int = 0  # task imports can update tasks that already exist
    skipped: int = 0
    failed: int
    bill_codes_added: int
    bill_codes_created: int = 0
    warnings: list[str] = []  # file-level notes, e.g. bill-code rows naming a project that isn't in the file
    results: list[ProjectImportRowResult]


class ProjectApproversIn(BaseModel):
    user_ids: list[str] = Field(default_factory=list, max_length=10)


class ProjectApprovalLevelsSet(BaseModel):
    """Replaces a project's approval hierarchy. The first item is Level 1; each level needs one approver at least."""
    levels: list[ProjectApproversIn] = Field(default_factory=list, max_length=5)


class ProjectApproverOut(BaseModel):
    user_id: str
    full_name: str
    email: Optional[str] = None


class ProjectApprovalLevelOut(BaseModel):
    level: int
    approvers: list[ProjectApproverOut]

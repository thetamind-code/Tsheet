"""Pydantic models for the user-hierarchy view:
Organization -> Manager (reports-to chain) -> Project -> Employee."""
from typing import Optional

from pydantic import BaseModel


class HierarchyMember(BaseModel):
    id: str
    name: str
    email: str
    role: Optional[str] = None  # access level: employee / manager / admin
    role_name: Optional[str] = None  # project role from their assignment, if any
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class HierarchyProject(BaseModel):
    id: str
    name: str
    status: str
    members: list[HierarchyMember]


class HierarchyManager(BaseModel):
    id: Optional[str] = None  # None = projects without a manager
    name: str
    email: Optional[str] = None
    role: Optional[str] = None  # "admin" or "manager"; None for the "no manager assigned" bucket
    projects: list[HierarchyProject]
    # Managers who report to this one (the "reports to" chain, one level down).
    reports: list["HierarchyManager"] = []
    # Employees who report directly to this person (shown whether or not they are on a project).
    employees: list[HierarchyMember] = []


class HierarchyOrganization(BaseModel):
    id: Optional[str] = None  # None = projects not assigned to any organization
    name: str
    managers: list[HierarchyManager]


class HierarchyOption(BaseModel):
    id: str
    name: str
    manager_id: Optional[str] = None        # projects: who manages it
    organization_id: Optional[str] = None   # projects: its organization


class HierarchyOptions(BaseModel):
    """What a manager may filter on: only the people, projects and organizations under their own hierarchy."""
    organizations: list[HierarchyOption] = []
    managers: list[HierarchyOption] = []
    projects: list[HierarchyOption] = []


class HierarchyOut(BaseModel):
    organizations: list[HierarchyOrganization]
    options: Optional[HierarchyOptions] = None   # only for a manager's (scoped) view

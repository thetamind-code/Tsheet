"""Pydantic models for project assignments: a user assigned to a project, for
a date range, in a project role — which automatically carries the bill code
(and rate) mapped to that role on the project."""
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel


class AssignmentCreate(BaseModel):
    project_id: str
    user_id: str
    role_id: str
    start_date: date
    end_date: date


class AssignmentOut(BaseModel):
    id: str
    assignment_code: Optional[str] = None
    project_id: str
    project_name: str
    user_id: str
    user_name: str
    user_email: str
    role_id: str
    role_name: str
    bill_code_id: str
    bill_code: str
    bill_rate: float
    start_date: date
    end_date: date
    created_at: datetime


class MyAssignedProjectOut(BaseModel):
    """One row per project the signed-in user is assigned to."""
    project_id: str
    project_name: str
    client_name: Optional[str] = None
    manager_name: Optional[str] = None
    status: str
    total_hours: float  # hours the user has logged against the project
    assigned_hours: float  # working days (Mon-Fri) in their assignment(s) x 8h

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

TaskStatus = Literal["todo", "in_progress", "blocked", "done", "cancelled"]
OPEN_STATUSES = ("todo", "in_progress", "blocked")


class TaskIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=4000)
    is_milestone: bool = False
    status: TaskStatus = "todo"
    owner_id: Optional[str] = None
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[float] = Field(default=None, ge=0, le=100_000)
    external_id: Optional[str] = Field(default=None, max_length=100)
    # Tasks of the same project that must finish before this one can start.
    depends_on: list[str] = Field(default_factory=list, max_length=100)


class TaskUpdate(BaseModel):
    """Only the fields that are sent are changed; a null clears an optional field."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=4000)
    is_milestone: Optional[bool] = None
    status: Optional[TaskStatus] = None
    owner_id: Optional[str] = None
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[float] = Field(default=None, ge=0, le=100_000)
    depends_on: Optional[list[str]] = Field(default=None, max_length=100)  # null = leave as is; [] = remove all


class TaskOut(BaseModel):
    id: str
    project_id: str
    project_name: Optional[str] = None
    external_id: Optional[str] = None
    name: str
    description: Optional[str] = None
    is_milestone: bool = False
    status: TaskStatus
    owner_id: Optional[str] = None
    owner_name: Optional[str] = None
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[float] = None
    logged_hours: float = 0
    completed_at: Optional[datetime] = None
    is_overdue: bool = False
    depends_on: list[str] = []          # ids of the tasks that must finish first
    waiting_on: int = 0                 # how many of those are still unfinished
    schedule_conflict: bool = False     # starts before a predecessor is due to finish
    # Only on "my tasks": the person asking owns it.
    is_mine: bool = False
    created_at: datetime
    updated_at: datetime


class TaskPerson(BaseModel):
    """Someone a task can be assigned to: on the project as its manager, a member or an assigned employee."""
    id: str
    name: str
    email: str
    role: Optional[str] = None      # project role(s) from their assignment, e.g. "Developer"
    is_manager: bool = False

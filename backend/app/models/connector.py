from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.models.project import ProjectImportOut

SourceType = Literal["file", "http"]
Target = Literal["projects", "tasks"]  # what a connector imports


Frequency = Literal["none", "hourly", "daily", "weekly", "monthly"]


class Schedule(BaseModel):
    """When a URL / API connector runs by itself. Times are in the schedule's own zone (tz_offset, minutes east of UTC)."""
    frequency: Frequency = "none"
    time: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")   # HH:MM; for hourly only the minutes count
    weekday: int = Field(default=0, ge=0, le=6)                    # weekly: 0 = Monday
    day: int = Field(default=1, ge=1, le=28)                       # monthly
    tz_offset: int = Field(default=0, ge=-840, le=840)


class ScheduleOut(Schedule):
    next_run_at: Optional[str] = None   # UTC, ISO 8601
    failures: int = 0                   # consecutive failed scheduled runs
    note: Optional[str] = None          # why the schedule was switched off


class ConnectorIn(BaseModel):
    organization_id: Optional[str] = None   # superuser picks it; an organization's admin always uses their own
    name: str = Field(min_length=1, max_length=150)
    target: Target = "projects"
    source_type: SourceType
    config: dict[str, Any] = {}   # file: {format, delimiter}; http: {url, method, format, auth, headers, query, records_path, pagination}
    # projects: {fields, bill_fields, sheet, bill_sheet, bill_project_key, bill_codes_path, defaults, status_map, date_format}
    # tasks:    {fields, sheet, defaults, status_map, date_format, on_existing: skip | update | fail}
    mapping: dict[str, Any] = {}
    on_duplicate: Literal["skip", "fail"] = "skip"
    schedule: Schedule = Schedule()


class RunSummary(BaseModel):
    id: str
    connector_id: str
    status: str  # success | partial | failed
    started_at: str
    finished_at: Optional[str] = None
    source_rows: int = 0
    created: int = 0
    skipped: int = 0
    failed: int = 0
    bill_codes_added: int = 0
    bill_codes_created: int = 0
    error: Optional[str] = None
    triggered_by_name: Optional[str] = None
    trigger: str = "manual"   # manual | schedule


class RunDetail(RunSummary):
    report: Optional[ProjectImportOut] = None


class ConnectorOut(BaseModel):
    id: str
    organization_id: Optional[str] = None
    organization_name: Optional[str] = None
    name: str
    target: Target = "projects"
    source_type: SourceType
    config: dict[str, Any]   # secrets are masked
    mapping: dict[str, Any]
    on_duplicate: str
    created_at: str
    updated_at: str
    last_run: Optional[RunSummary] = None
    schedule: ScheduleOut = ScheduleOut()


class DetectIn(BaseModel):
    connector_id: Optional[str] = None  # reuse a saved connector's stored secrets
    target: Target = "projects"
    source_type: SourceType
    config: dict[str, Any] = {}
    mapping: dict[str, Any] = {}


class FieldDef(BaseModel):
    key: str
    label: str
    required: bool
    hint: str


class ConnectorSchema(BaseModel):
    project_fields: list[FieldDef]
    bill_fields: list[FieldDef]
    task_fields: list[FieldDef] = []


class DetectOut(BaseModel):
    format: str
    sheets: dict[str, list[str]]
    fields: list[str]
    bill_sheet_fields: list[str]
    array_paths: dict[str, list[str]]
    preview: list[dict[str, Any]]
    record_count: int
    suggested_mapping: dict[str, Any]
    mapped_preview: list[dict[str, Any]] = []   # how the first projects / tasks look after mapping (when a mapping was sent)
    notes: list[str] = []

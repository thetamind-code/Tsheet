from datetime import date, timedelta

from typing import Optional, Union

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.db.database import Database, get_db
from app.dependencies import get_current_user, require_admin, require_feature, require_roles
from app.repositories import org_report_repo, timesheet_repo
from app.services import org_scope
from app.services import project_utilization_service, report_export_service, utilization_service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/me/hours-by-project", dependencies=[Depends(require_feature("reports"))])
def my_hours_by_project(
    start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=90)),
    end_date: date = Query(default_factory=date.today),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    return timesheet_repo.hours_by_project(db, current_user["id"], start_date, end_date)


@router.get("/me/hours-by-week", dependencies=[Depends(require_feature("reports"))])
def my_hours_by_week(
    weeks: int = Query(default=8, ge=1, le=52),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    return timesheet_repo.hours_by_week(db, current_user["id"], weeks)


@router.get("/team/summary")
def team_summary(
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    return timesheet_repo.team_summary(db, current_user["id"])


@router.get("/team/hours-by-project", dependencies=[Depends(require_feature("reports"))])
def team_hours_by_project(
    start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=90)),
    end_date: date = Query(default_factory=date.today),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    return timesheet_repo.team_hours_by_project(db, current_user["id"], start_date, end_date)


@router.get("/team/hours-by-week", dependencies=[Depends(require_feature("reports"))])
def team_hours_by_week(
    weeks: int = Query(default=8, ge=1, le=52),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    return timesheet_repo.team_hours_by_week(db, current_user["id"], weeks)


@router.get("/org/overview", dependencies=[Depends(require_feature("advanced_insights"))])
def org_overview(
    weeks: int = Query(default=12, ge=2, le=52),
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Organization-wide timesheet aggregates (all users, not just a team) for
    the admin Reports tab: weekly hours, timesheets by status, and the top
    projects / people by hours over the same window."""
    since = date.today() - timedelta(weeks=weeks)
    org = org_scope.scope_of(current_user)  # None for the superuser = every organization
    num = lambda v: float(v or 0)
    return {
        "hours_by_week": [
            {"week_start_date": str(r["week_start_date"])[:10], "hours": num(r["hours"]), "approved_hours": num(r["approved_hours"])}
            for r in org_report_repo.hours_by_week(db, since, org)
        ],
        "timesheets_by_status": [{"status": r["status"], "count": int(r["n"])} for r in org_report_repo.timesheets_by_status(db, org)],
        "hours_by_project": [{"name": r["name"], "hours": num(r["hours"])} for r in org_report_repo.hours_by_project(db, since, organization_id=org)],
        "hours_by_user": [{"name": r["name"], "hours": num(r["hours"])} for r in org_report_repo.hours_by_user(db, since, organization_id=org)],
    }


@router.get("/org/utilization", dependencies=[Depends(require_feature("advanced_insights"))])
def org_utilization(
    weeks: int = Query(default=12, ge=2, le=52),
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Logged and billable hours against capacity (40h/person/week) over the last
    `weeks` completed weeks: per week, per person and per manager's team."""
    return utilization_service.build(db, weeks, organization_id=org_scope.scope_of(current_user))


@router.get("/projects/utilization")
def project_utilization(
    project_id: Optional[str] = Query(default=None),
    start_date: date = Query(default_factory=lambda: date.today() - timedelta(days=83)),
    end_date: date = Query(default_factory=date.today),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Per-project utilization: submitted effort against capacity net of approved leave.
    Managers see their projects, org admins their organization's, the superuser all."""
    return project_utilization_service.build(db, current_user, start_date, end_date, project_id)


class ExportSheet(BaseModel):
    """One chart's data, exactly as the Reports tab shows it."""
    section: str = Field(default="", max_length=100)
    title: str = Field(min_length=1, max_length=200)
    subtitle: str = Field(default="", max_length=200)
    unit: str = Field(default="", max_length=8)  # "h" = hours
    kind: str = Field(default="hbar", pattern="^(donut|hbar|column|line)$")
    columns: list[str] = Field(min_length=1, max_length=12)
    rows: list[list[Union[str, int, float, None]]] = Field(max_length=2000)


class ExportRequest(BaseModel):
    sheets: list[ExportSheet] = Field(min_length=1, max_length=60)


class ExportFilesRequest(ExportRequest):
    format: str = Field(pattern="^(csv|json)$")


@router.post("/org/export-xlsx", dependencies=[Depends(require_feature("advanced_insights"))])
def export_org_reports_xlsx(payload: ExportRequest, current_user: dict = Depends(require_admin)):
    """Excel workbook of the Reports tab: an "All data" sheet (tidy, for Tableau /
    Power BI) plus one sheet with a native chart per report."""
    data = report_export_service.build_workbook(
        [s.model_dump() for s in payload.sheets], generated_on=date.today().isoformat()
    )
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="tsheet-reports-{date.today().isoformat()}.xlsx"'},
    )


@router.post("/org/export-zip", dependencies=[Depends(require_feature("advanced_insights"))])
def export_org_reports_zip(payload: ExportFilesRequest, current_user: dict = Depends(require_admin)):
    """A .zip with one CSV (or JSON) table per chart, plus an index — for Tableau / Power BI."""
    data = report_export_service.build_zip(
        [s.model_dump() for s in payload.sheets], payload.format, generated_on=date.today().isoformat()
    )
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="tsheet-reports-{payload.format}-{date.today().isoformat()}.zip"'
        },
    )

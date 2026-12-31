from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.dependencies import get_current_user, require_roles
from app.models.timesheet import RejectDecision, ReviewDecision, TimesheetOut, TimesheetUpsert
from app.services import approval_service, timesheet_service

router = APIRouter(prefix="/timesheets", tags=["timesheets"])


@router.get("/me", response_model=list[TimesheetOut])
def list_my_timesheets(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    return timesheet_service.list_mine(db, current_user)


@router.put("/me/draft", response_model=TimesheetOut)
def save_draft(payload: TimesheetUpsert, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    """Full replace of the draft timesheet's entries for the given week."""
    return timesheet_service.save_draft(db, current_user, payload)


@router.get("/team", response_model=list[TimesheetOut])
def list_team_timesheets(
    status: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),  # managers, admins, and anyone who approves for a project
    db: Database = Depends(get_db),
):
    return timesheet_service.list_team(db, current_user, status=status, search=search)


@router.get("/approver-status")
def approver_status(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    """Is this person named as an approver on any project? Drives the Approvals menu for employee-role users."""
    return {"is_approver": approval_service.is_project_approver(db, current_user)}


@router.get("/{timesheet_id}", response_model=TimesheetOut)
def get_timesheet(timesheet_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    return timesheet_service.get_owned_or_visible(db, timesheet_id, current_user)


@router.post("/{timesheet_id}/submit", response_model=TimesheetOut)
def submit_timesheet(timesheet_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    return timesheet_service.submit(db, current_user, timesheet_id)


@router.post("/{timesheet_id}/approve", response_model=TimesheetOut)
def approve_timesheet(
    timesheet_id: str,
    payload: ReviewDecision,
    current_user: dict = Depends(get_current_user),  # the service checks they are an approver (or a manager/admin)
    db: Database = Depends(get_db),
):
    return timesheet_service.approve(db, current_user, timesheet_id, payload.comment, payload.project_id)


@router.post("/{timesheet_id}/reopen", response_model=TimesheetOut)
def reopen_timesheet(
    timesheet_id: str,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Approved -> draft again. Only someone above the employee's own manager may do this."""
    return timesheet_service.reopen(db, current_user, timesheet_id)


@router.post("/{timesheet_id}/reject", response_model=TimesheetOut)
def reject_timesheet(
    timesheet_id: str,
    payload: RejectDecision,
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    return timesheet_service.reject(db, current_user, timesheet_id, payload.reason, payload.project_id)

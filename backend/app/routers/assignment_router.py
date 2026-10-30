"""Endpoints for project assignments (Admin: any project; manager: projects they manage) (user + project + project
role + date range, with the role's bill code mapped automatically). See
app/services/assignment_service.py for the rules."""
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.dependencies import get_current_user, require_admin, require_roles
from app.models.assignment import AssignmentCreate, AssignmentOut, MyAssignedProjectOut
from app.services import assignment_service, org_scope

router = APIRouter(prefix="/assignments", tags=["assignments"])


@router.get("/mine", response_model=list[AssignmentOut])
def my_assignments(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    """The caller's own assignments — what the timesheet uses to limit which
    projects/days they can log time against."""
    return assignment_service.list_for_user(db, current_user["id"])


@router.get("/mine/projects", response_model=list[MyAssignedProjectOut])
def my_assigned_projects(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    """Per-project summary for the signed-in user: manager, client, status,
    hours logged and hours assigned."""
    return assignment_service.my_projects(db, current_user["id"])


@router.get("/managed", response_model=list[AssignmentOut])
def managed_assignments(current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    """Assignments on the projects the caller manages (read-only for a manager)."""
    return assignment_service.list_for_manager(db, current_user["id"])


@router.get("", response_model=list[AssignmentOut])
def list_assignments(
    project_id: Optional[str] = Query(default=None),
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    return assignment_service.list_assignments(db, project_id, organization_id=org_scope.scope_of(current_user))


@router.post("", response_model=AssignmentOut, status_code=201)
def create_assignment(
    payload: AssignmentCreate,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """An Admin can assign on any project; a manager only on projects they manage."""
    return assignment_service.create_assignment(db, payload, current_user)


@router.delete("/{assignment_id}", status_code=204)
def delete_assignment(
    assignment_id: str,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    assignment_service.delete_assignment(db, assignment_id, current_user)

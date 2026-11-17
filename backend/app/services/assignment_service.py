"""
Project assignments — the "Create Assignment" feature.

Creating one assigns a user to a project for a date range in a project role,
and AUTOMATICALLY maps the bill code (and rate) that is mapped to that role on
the project. Rules:
  * the role must be mapped to a bill code on that project (set in the
    project's Edit dialog) — otherwise there's nothing to map;
  * start <= end, and the assignment's end date must be BEFORE the project's
    end date (when the project has one);
  * a user can't have two overlapping assignments on the same project.
The user is also added to the project's members (if not already) so they can
log time against it, and removed again when their last assignment on it is
deleted. The bill code/rate are snapshotted on the assignment.
"""
from datetime import date

from app.db.database import Database
from app.dependencies import is_admin
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.assignment import AssignmentCreate, AssignmentOut, MyAssignedProjectOut
from app.repositories import assignment_repo, project_bill_code_repo, project_repo, role_repo, user_repo
from app.services import assignment_timesheet_service, org_scope


def _out(row: dict) -> AssignmentOut:
    return AssignmentOut(**{**row, "bill_rate": float(row["bill_rate"]), "created_at": row["created_at"]})


def list_assignments(db: Database, project_id: str | None = None, organization_id: str | None = None) -> list[AssignmentOut]:
    return [_out(r) for r in assignment_repo.list_assignments(db, project_id, organization_id)]


def list_for_manager(db: Database, manager_id: str) -> list[AssignmentOut]:
    return [_out(r) for r in assignment_repo.list_for_manager(db, manager_id)]


def create_assignment(db: Database, payload: AssignmentCreate, actor: dict | None = None) -> AssignmentOut:
    project = project_repo.get_by_id(db, payload.project_id)
    if not project:
        raise NotFoundError("Project not found.")
    # A manager can only assign people to a project they manage (an Admin to any).
    if actor is not None:
        org_scope.ensure_project(actor, project)
    if actor is not None and not is_admin(actor) and project.get("manager_id") != actor["id"]:
        raise ForbiddenError("You can only create assignments on projects you manage.")
    user = user_repo.get_by_id(db, payload.user_id)
    if not user or user["role"] == "admin":
        raise NotFoundError("User not found.")
    if not role_repo.get_role(db, payload.role_id):
        raise NotFoundError("Project role not found.")

    if payload.end_date < payload.start_date:
        raise ConflictError("The assignment's end date can't be before its start date.")
    project_end = project.get("end_date")
    if isinstance(project_end, str):  # SQLite returns ISO strings, MySQL returns date objects
        project_end = date.fromisoformat(project_end[:10])
    if project_end and payload.end_date >= project_end:
        raise ConflictError(f"The assignment's end date must be before the project's end date ({project_end}).")

    mapped = project_bill_code_repo.get_for_project_role(db, payload.project_id, payload.role_id)
    if not mapped:
        raise ConflictError(
            "This project role has no bill code mapped on this project. Map one in the project's Edit dialog first."
        )
    if assignment_repo.has_overlap(db, payload.project_id, payload.user_id, payload.start_date, payload.end_date):
        raise ConflictError("This user already has an assignment on this project that overlaps those dates.")

    row = assignment_repo.create(
        db,
        project_id=payload.project_id,
        user_id=payload.user_id,
        role_id=payload.role_id,
        bill_code_id=mapped["bill_code_id"],
        bill_rate=float(mapped["bill_rate"]),
        start_date=payload.start_date,
        end_date=payload.end_date,
        organization_id=project.get("organization_id"),
    )
    if not assignment_repo.is_member(db, payload.project_id, payload.user_id):
        project_repo.add_member(db, payload.project_id, payload.user_id)
    # A draft timesheet for every week of the period, filled with the project's bill hours.
    assignment_timesheet_service.fill_for_assignment(db, row)
    return _out(row)


def delete_assignment(db: Database, assignment_id: str, actor: dict | None = None) -> None:
    row = assignment_repo.get_assignment(db, assignment_id)
    if not row:
        raise NotFoundError("Assignment not found.")
    if actor is not None:
        org_scope.ensure_project(actor, project_repo.get_by_id(db, row["project_id"]) or {})
    if actor is not None and not is_admin(actor):
        project = project_repo.get_by_id(db, row["project_id"])
        if not project or project.get("manager_id") != actor["id"]:
            raise ForbiddenError("You can only remove assignments on projects you manage.")
    assignment_repo.delete(db, assignment_id)
    assignment_timesheet_service.clear_for_assignment(db, row)
    if assignment_repo.count_for_user_project(db, row["project_id"], row["user_id"]) == 0:
        project_repo.remove_member(db, row["project_id"], row["user_id"])


def list_for_user(db: Database, user_id: str) -> list[AssignmentOut]:
    return [_out(r) for r in assignment_repo.list_for_user(db, user_id)]


HOURS_PER_WORKDAY = 8


def _workdays(start, end) -> int:
    """Mon-Fri days from start to end inclusive."""
    if isinstance(start, str):
        start = date.fromisoformat(str(start)[:10])
    if isinstance(end, str):
        end = date.fromisoformat(str(end)[:10])
    days = (end - start).days + 1
    full, extra = divmod(days, 7)
    count = full * 5
    for i in range(extra):
        if (start.weekday() + full * 7 + i) % 7 < 5:
            count += 1
    return count


def my_projects(db: Database, user_id: str) -> list[MyAssignedProjectOut]:
    """Projects the user is assigned to, with hours logged vs. hours assigned
    (working days across all their assignments on the project x 8h)."""
    assigned: dict[str, float] = {}
    for a in assignment_repo.list_for_user(db, user_id):
        assigned[a["project_id"]] = assigned.get(a["project_id"], 0) + _workdays(a["start_date"], a["end_date"]) * HOURS_PER_WORKDAY
    details = assignment_repo.project_details(db, list(assigned))
    logged = assignment_repo.logged_hours_by_project(db, user_id)
    overtime = assignment_repo.overtime_codes_for_user(db, user_id)
    out = [
        MyAssignedProjectOut(
            project_id=pid,
            project_name=details[pid]["name"],
            client_name=details[pid]["client_name"],
            manager_name=details[pid]["manager_name"],
            status=details[pid]["status"],
            total_hours=logged.get(pid, 0.0),
            standard_hours=float(details[pid].get("bill_hours") or 8),
            overtime_enabled=pid in overtime,
            overtime_percent=(overtime.get(pid) or {}).get("percent"),
            overtime_rate=(overtime.get(pid) or {}).get("rate"),
            assigned_hours=hrs,
        )
        for pid, hrs in assigned.items()
        if pid in details
    ]
    return sorted(out, key=lambda r: r.project_name.lower())

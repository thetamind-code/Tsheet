"""
Tasks and milestones of a project.

  * A project's manager (or any admin) creates, edits and deletes tasks.
  * A task's owner can move their own task through its status.
  * Anyone on the project can see its tasks; hours can be logged against an open task
    (not a milestone, which is a dated marker) from the timesheet.
  * Deleting a task keeps the hours already logged against it (they stay on the timesheet
    under the task's name, just no longer linked).
"""
from datetime import date, datetime, timezone
from typing import Optional

from app.core.security import utcnow_iso
from app.db.database import Database
from app.dependencies import is_admin
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.task import OPEN_STATUSES, TaskIn, TaskOut, TaskPerson, TaskUpdate
from app.repositories import project_repo, task_repo
from app.services import notification_service, org_scope


def _d(v) -> Optional[date]:
    if v in (None, ""):
        return None
    return v if isinstance(v, date) and not isinstance(v, datetime) else date.fromisoformat(str(v)[:10])


_DONE = ("done", "cancelled")


def _links(row: dict, deps: dict[str, list[str]], brief: dict[str, dict]) -> dict:
    """depends_on / waiting_on / schedule_conflict for one task, given its project's links."""
    ids = [d for d in deps.get(row["id"], []) if d in brief]
    waiting = sum(1 for d in ids if brief[d]["status"] not in _DONE)
    start = _d(row.get("start_date")) or (_d(row.get("due_date")) if row.get("is_milestone") else None)
    latest = max((x for x in (_d(brief[d]["due_date"]) for d in ids if brief[d]["status"] != "cancelled") if x), default=None)
    return {"depends_on": ids, "waiting_on": waiting, "schedule_conflict": bool(start and latest and start < latest)}


def to_out(row: dict, *, viewer_id: Optional[str] = None, links: Optional[dict] = None) -> TaskOut:
    due = _d(row.get("due_date"))
    status = row["status"]
    return TaskOut(
        **(links or {}),
        id=row["id"], project_id=row["project_id"], project_name=row.get("project_name"),
        external_id=row.get("external_id"), name=row["name"], description=row.get("description"),
        is_milestone=bool(row.get("is_milestone")), status=status,
        owner_id=row.get("owner_id"), owner_name=row.get("owner_name"),
        start_date=_d(row.get("start_date")), due_date=due,
        estimated_hours=None if row.get("estimated_hours") is None else float(row["estimated_hours"]),
        logged_hours=float(row.get("logged_hours") or 0),
        completed_at=row.get("completed_at"),
        is_overdue=bool(due and status in OPEN_STATUSES and due < date.today()),
        is_mine=bool(viewer_id and row.get("owner_id") == viewer_id),
        created_at=row["created_at"], updated_at=row["updated_at"],
    )


def _project(db: Database, project_id: str) -> dict:
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    return project


def can_manage(user: dict, project: dict) -> bool:
    if is_admin(user):
        scope = org_scope.scope_of(user)  # an org admin manages only their own organization's projects
        return scope is None or project.get("organization_id") == scope
    return project.get("manager_id") == user["id"]


def _require_manage(user: dict, project: dict) -> None:
    if not can_manage(user, project):
        raise ForbiddenError("Only the project's manager can change its tasks.")


def _require_view(db: Database, user: dict, project: dict) -> None:
    if can_manage(user, project) or task_repo.user_on_project(db, project["id"], user["id"]):
        return
    raise ForbiddenError("You don't have access to this project's tasks.")


def _validate(db: Database, project: dict, v: dict) -> None:
    """Rules on the final values of a task."""
    if not str(v.get("name") or "").strip():
        raise ConflictError("Give the task a name.")
    start, due = _d(v.get("start_date")), _d(v.get("due_date"))
    if start and due and due < start:
        raise ConflictError("The due date can't be before the start date.")
    if v.get("is_milestone"):
        if not due:
            raise ConflictError("A milestone needs a due date.")
        if v.get("estimated_hours") not in (None, 0, 0.0):
            raise ConflictError("A milestone has no hours estimate; hours are logged on tasks.")
    owner = v.get("owner_id")
    if owner and not task_repo.user_on_project(db, project["id"], owner):
        raise ConflictError("The owner must be on this project (its manager, a member or an assigned person).")


def _completion(status: str, previous: Optional[dict]) -> Optional[str]:
    """completed_at follows the status: set when a task becomes done, cleared when reopened."""
    if status == "done":
        return (previous or {}).get("completed_at") or utcnow_iso()
    return None


def check_deps(db: Database, project_id: str, task_id: Optional[str], wanted: list[str], *, extra_edges: Optional[dict] = None) -> list[str]:
    """Predecessors must be other tasks of the same project and must not make a loop.

    Returns the cleaned list. `task_id` is None for a task being created (it can't be in a loop yet).
    """
    wanted = list(dict.fromkeys(wanted))
    if not wanted:
        return []
    brief = task_repo.brief_for_projects(db, [project_id])
    for dep in wanted:
        if dep == task_id:
            raise ConflictError("A task can't depend on itself.")
        if dep not in brief:
            raise ConflictError("A task can only depend on other tasks of the same project.")
    if task_id:
        graph = task_repo.deps_for_projects(db, [project_id])
        graph[task_id] = wanted  # as it will be after the change
        seen: set[str] = set()
        stack = list(wanted)
        while stack:
            cur = stack.pop()
            if cur == task_id:
                raise ConflictError("That would make a loop: a task can't depend, directly or through others, on something that depends on it.")
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(graph.get(cur, []))
    return wanted


# ---- reading ------------------------------------------------------------------

def _outs(db: Database, rows: list[dict], user: dict) -> list[TaskOut]:
    pids = list(dict.fromkeys(r["project_id"] for r in rows))
    deps, brief = task_repo.deps_for_projects(db, pids), task_repo.brief_for_projects(db, pids)
    return [to_out(r, viewer_id=user["id"], links=_links(r, deps, brief)) for r in rows]


def _out_one(db: Database, row: dict, user: dict) -> TaskOut:
    return _outs(db, [row], user)[0]


def list_for_project(db: Database, user: dict, project_id: str) -> list[TaskOut]:
    project = _project(db, project_id)
    _require_view(db, user, project)
    return _outs(db, task_repo.list_for_project(db, project_id), user)


def people(db: Database, user: dict, project_id: str) -> list[TaskPerson]:
    """Who a task on this project can be assigned to (shown to the project's manager and admins)."""
    project = _project(db, project_id)
    _require_manage(user, project)
    return [
        TaskPerson(id=u["id"], name=u["full_name"], email=u["email"], role=", ".join(u["roles"]) or None, is_manager=bool(u["is_manager"]))
        for u in task_repo.people_on_project(db, project_id)
    ]


def my_open_tasks(db: Database, user: dict) -> list[TaskOut]:
    """Tasks the person can log time against: open tasks of the active projects they're assigned to."""
    rows = task_repo.list_open_for_projects(db, task_repo.assigned_project_ids(db, user["id"]))
    out = _outs(db, rows, user)
    out.sort(key=lambda t: (t.project_name or "", not t.is_mine, t.name.lower()))
    return out


# ---- writing ------------------------------------------------------------------

def create(db: Database, user: dict, project_id: str, payload: TaskIn) -> TaskOut:
    project = _project(db, project_id)
    _require_manage(user, project)
    values = payload.model_dump()
    depends_on = values.pop("depends_on", [])
    values["name"] = values["name"].strip()
    values["external_id"] = (values.get("external_id") or "").strip() or None
    _validate(db, project, values)
    if task_repo.get_by_name(db, project_id, values["name"]):
        raise ConflictError(f"This project already has a task named \"{values['name']}\".")
    if values["external_id"] and task_repo.get_by_external(db, project_id, values["external_id"]):
        raise ConflictError(f"This project already has a task with the reference \"{values['external_id']}\".")
    values["completed_at"] = _completion(values["status"], None)
    depends_on = check_deps(db, project_id, None, depends_on)
    row = task_repo.create(db, project_id=project_id, created_by=user["id"], values=values)
    if depends_on:
        task_repo.set_deps(db, row["id"], depends_on)
    _notify_owner(db, user, project, row)
    db.commit()
    return _out_one(db, row, user)


def update(db: Database, user: dict, task_id: str, payload: TaskUpdate) -> TaskOut:
    task = task_repo.get(db, task_id)
    if not task:
        raise NotFoundError("Task not found.")
    project = _project(db, task["project_id"])
    fields = payload.model_dump(exclude_unset=True)
    if fields.get("name") is None:
        fields.pop("name", None)
    if fields.get("is_milestone") is None:
        fields.pop("is_milestone", None)
    if fields.get("status") is None:
        fields.pop("status", None)
    depends_on = fields.pop("depends_on", None)

    if not can_manage(user, project):
        # The owner may only move their own task through its status.
        if task.get("owner_id") != user["id"]:
            raise ForbiddenError("Only the project's manager or the task's owner can change it.")
        if set(fields) - {"status"} or depends_on is not None:
            raise ForbiddenError("The task's owner can change its status; the manager changes everything else.")

    if not fields and depends_on is None:
        return _out_one(db, task, user)
    if "name" in fields:
        fields["name"] = fields["name"].strip()
    merged = {**task, **fields}
    _validate(db, project, merged)
    if "name" in fields and fields["name"].lower() != task["name"].lower():
        if task_repo.get_by_name(db, task["project_id"], fields["name"]):
            raise ConflictError(f"This project already has a task named \"{fields['name']}\".")
    if "status" in fields:
        fields["completed_at"] = _completion(fields["status"], task)
    if depends_on is not None:
        depends_on = check_deps(db, task["project_id"], task_id, depends_on)
    row = task_repo.update(db, task_id, fields)
    if depends_on is not None:
        task_repo.set_deps(db, task_id, depends_on)
    if "owner_id" in fields and fields["owner_id"] != task.get("owner_id"):
        _notify_owner(db, user, project, row)
    db.commit()
    return _out_one(db, row, user)


def delete(db: Database, user: dict, task_id: str) -> None:
    task = task_repo.get(db, task_id)
    if not task:
        raise NotFoundError("Task not found.")
    _require_manage(user, _project(db, task["project_id"]))
    # Logged hours keep their task_name (see replace_entries), the link is just dropped (ON DELETE SET NULL).
    task_repo.delete(db, task_id)
    db.commit()


def _notify_owner(db: Database, actor: dict, project: dict, task: dict) -> None:
    owner = task.get("owner_id")
    if owner and owner != actor["id"]:
        due = f", due {str(task['due_date'])[:10]}" if task.get("due_date") else ""
        notification_service.notify(
            db, "task_assigned", owner,
            f"{actor['full_name']} assigned you the task \"{task['name']}\" on {project['name']}{due}. Log your hours against it from My Timesheet.",
        )


# ---- used by the timesheet -----------------------------------------------------

def validate_entry_task(db: Database, *, project_id: str, task_id: str, timesheet_id: Optional[str]) -> dict:
    """The task a timesheet entry points at must belong to that project and be loggable."""
    task = task_repo.get(db, task_id)
    if not task or task["project_id"] != project_id:
        raise NotFoundError("One of the selected tasks doesn't belong to its project any more. Pick the task again.")
    if task.get("is_milestone"):
        raise ConflictError(f"\"{task['name']}\" is a milestone. Log hours on a task instead.")
    if task["status"] not in OPEN_STATUSES and not (timesheet_id and task_repo.used_in_timesheet(db, timesheet_id, task_id)):
        raise ConflictError(f"\"{task['name']}\" is {task['status'].replace('_', ' ')}. Choose an open task.")
    return task

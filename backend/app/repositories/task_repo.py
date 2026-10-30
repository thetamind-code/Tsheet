"""Raw, parameterized SQL for `project_tasks`."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_SELECT = """
    SELECT t.*, p.name AS project_name, u.full_name AS owner_name,
           COALESCE((SELECT SUM(e.hours) FROM timesheet_entries e WHERE e.task_id = t.id), 0) AS logged_hours
    FROM project_tasks t
    JOIN projects p ON p.id = t.project_id
    LEFT JOIN users u ON u.id = t.owner_id
"""

_FIELDS = (
    "external_id", "name", "description", "is_milestone", "status", "owner_id",
    "start_date", "due_date", "estimated_hours", "completed_at",
)


def get(db: Database, task_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE t.id = ?", (task_id,))


def list_for_project(db: Database, project_id: str) -> list[dict]:
    return db.fetch_all(
        _SELECT + " WHERE t.project_id = ? ORDER BY t.is_milestone DESC, "
        "CASE WHEN t.due_date IS NULL THEN 1 ELSE 0 END, t.due_date, t.created_at",
        (project_id,),
    )


def list_open_for_projects(db: Database, project_ids: list[str]) -> list[dict]:
    """Tasks people can log time against: not a milestone, not done / cancelled."""
    if not project_ids:
        return []
    marks = ", ".join("?" for _ in project_ids)
    return db.fetch_all(
        _SELECT + f" WHERE t.project_id IN ({marks}) AND t.is_milestone = 0 AND t.status IN ('todo', 'in_progress', 'blocked') "
        "ORDER BY p.name, t.name",
        tuple(project_ids),
    )


def get_by_external(db: Database, project_id: str, external_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE t.project_id = ? AND t.external_id = ?", (project_id, external_id))


def get_by_name(db: Database, project_id: str, name: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE t.project_id = ? AND LOWER(t.name) = LOWER(?)", (project_id, name))


def create(db: Database, *, project_id: str, created_by: Optional[str], values: dict) -> dict:
    task_id = new_uuid()
    now = utcnow_iso()
    v = {k: values.get(k) for k in _FIELDS}
    v["is_milestone"] = 1 if v.get("is_milestone") else 0
    v["status"] = v.get("status") or "todo"
    db.execute_write(
        f"""
        INSERT INTO project_tasks (id, project_id, {", ".join(_FIELDS)}, created_by, created_at, updated_at)
        VALUES (?, ?, {", ".join("?" for _ in _FIELDS)}, ?, ?, ?)
        """,
        (task_id, project_id, *[v[k] for k in _FIELDS], created_by, now, now),
    )
    return get(db, task_id)


def update(db: Database, task_id: str, fields: dict) -> Optional[dict]:
    fields = {k: v for k, v in fields.items() if k in _FIELDS}
    if "is_milestone" in fields:
        fields["is_milestone"] = 1 if fields["is_milestone"] else 0
    if fields:
        fields["updated_at"] = utcnow_iso()
        db.execute_write(
            f"UPDATE project_tasks SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), task_id),
        )
    return get(db, task_id)


def delete(db: Database, task_id: str) -> None:
    db.execute_write("DELETE FROM project_tasks WHERE id = ?", (task_id,))


def used_in_timesheet(db: Database, timesheet_id: str, task_id: str) -> bool:
    row = db.fetch_one(
        "SELECT 1 AS present FROM timesheet_entries WHERE timesheet_id = ? AND task_id = ?", (timesheet_id, task_id)
    )
    return bool(row)


def user_on_project(db: Database, project_id: str, user_id: str) -> bool:
    """The person manages the project, is a member of it, or has an assignment on it."""
    row = db.fetch_one(
        """
        SELECT 1 AS present FROM projects p
        WHERE p.id = ? AND (
            p.manager_id = ?
            OR EXISTS (SELECT 1 FROM project_members pm WHERE pm.project_id = p.id AND pm.user_id = ?)
            OR EXISTS (SELECT 1 FROM project_assignments a WHERE a.project_id = p.id AND a.user_id = ?)
        )
        """,
        (project_id, user_id, user_id, user_id),
    )
    return bool(row)


def assigned_project_ids(db: Database, user_id: str) -> list[str]:
    rows = db.fetch_all(
        "SELECT DISTINCT a.project_id FROM project_assignments a JOIN projects p ON p.id = a.project_id "
        "WHERE a.user_id = ? AND p.status = 'active'",
        (user_id,),
    )
    return [r["project_id"] for r in rows]


# ---- dependencies (finish-to-start) ---------------------------------------------

def deps_for_projects(db: Database, project_ids: list[str]) -> dict[str, list[str]]:
    """task id -> ids of the tasks it waits for, for every task of the given projects."""
    if not project_ids:
        return {}
    marks = ", ".join("?" for _ in project_ids)
    rows = db.fetch_all(
        f"SELECT d.task_id, d.depends_on_id FROM task_dependencies d JOIN project_tasks t ON t.id = d.task_id "
        f"WHERE t.project_id IN ({marks})",
        tuple(project_ids),
    )
    out: dict[str, list[str]] = {}
    for r in rows:
        out.setdefault(r["task_id"], []).append(r["depends_on_id"])
    return out


def brief_for_projects(db: Database, project_ids: list[str]) -> dict[str, dict]:
    """task id -> {status, start_date, due_date}, used to judge predecessors."""
    if not project_ids:
        return {}
    marks = ", ".join("?" for _ in project_ids)
    rows = db.fetch_all(
        f"SELECT id, status, start_date, due_date FROM project_tasks WHERE project_id IN ({marks})", tuple(project_ids)
    )
    return {r["id"]: r for r in rows}


def set_deps(db: Database, task_id: str, depends_on: list[str]) -> None:
    """Replaces the task's predecessors."""
    db.execute_write("DELETE FROM task_dependencies WHERE task_id = ?", (task_id,))
    for dep in dict.fromkeys(depends_on):
        db.execute_write("INSERT INTO task_dependencies (task_id, depends_on_id) VALUES (?, ?)", (task_id, dep))


def add_dep(db: Database, task_id: str, depends_on_id: str) -> None:
    if not db.fetch_one("SELECT 1 AS present FROM task_dependencies WHERE task_id = ? AND depends_on_id = ?", (task_id, depends_on_id)):
        db.execute_write("INSERT INTO task_dependencies (task_id, depends_on_id) VALUES (?, ?)", (task_id, depends_on_id))


def people_on_project(db: Database, project_id: str) -> list[dict]:
    """People a task can be given to: the project's manager, its members and anyone assigned to it."""
    users = db.fetch_all(
        """
        SELECT u.id, u.full_name, u.email, CASE WHEN u.id = p.manager_id THEN 1 ELSE 0 END AS is_manager
        FROM users u JOIN projects p ON p.id = ?
        WHERE (
            u.id = p.manager_id
            OR EXISTS (SELECT 1 FROM project_members pm WHERE pm.project_id = p.id AND pm.user_id = u.id)
            OR EXISTS (SELECT 1 FROM project_assignments a WHERE a.project_id = p.id AND a.user_id = u.id)
        )
        ORDER BY u.full_name
        """,
        (project_id,),
    )
    roles = db.fetch_all(
        "SELECT a.user_id, r.name AS role_name FROM project_assignments a LEFT JOIN roles r ON r.id = a.role_id WHERE a.project_id = ?",
        (project_id,),
    )
    by_user: dict[str, list[str]] = {}
    for r in roles:
        if r.get("role_name") and r["role_name"] not in by_user.setdefault(r["user_id"], []):
            by_user[r["user_id"]].append(r["role_name"])
    for u in users:
        u["roles"] = by_user.get(u["id"], [])
    return users

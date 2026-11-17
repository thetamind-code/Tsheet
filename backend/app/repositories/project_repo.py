"""Raw, parameterized SQL for `projects` and `project_members`."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_SELECT_PROJECT = """
    SELECT
        p.*,
        u.full_name AS manager_name,
        o.name AS organization_name,
        COALESCE((
            SELECT SUM(e.hours) FROM timesheet_entries e WHERE e.project_id = p.id
        ), 0) AS total_hours
    FROM projects p
    LEFT JOIN users u ON u.id = p.manager_id
    LEFT JOIN organizations o ON o.id = p.organization_id
"""


CODE_PREFIX = "PRJ-"  # used when the project has no organization (or the organization has no code yet)


def code_prefix(db: Database, organization_id: Optional[str]) -> str:
    """Project codes are PRJ-<organization code>-0001, e.g. PRJ-ABC-0001. Plain PRJ-0001 without an organization code."""
    org = db.fetch_one("SELECT code FROM organizations WHERE id = ?", (organization_id,)) if organization_id else None
    code = ((org or {}).get("code") or "").strip()
    return f"{CODE_PREFIX}{code}-" if code else CODE_PREFIX


def next_project_code(db: Database, organization_id: Optional[str] = None) -> str:
    """The next free PRJ-ABC-0001 style code: one past the highest number already used under that prefix."""
    prefix = code_prefix(db, organization_id)
    rows = db.fetch_all("SELECT project_code FROM projects WHERE project_code LIKE ?", (prefix + "%",))
    top = 0
    for r in rows:
        tail = (r["project_code"] or "")[len(prefix):]
        if tail.isdigit():
            top = max(top, int(tail))
    return f"{prefix}{top + 1:04d}"


def get_by_code(db: Database, project_code: str) -> Optional[dict]:
    return db.fetch_one("SELECT id FROM projects WHERE LOWER(project_code) = LOWER(?)", (project_code,))


def create_project(
    db: Database,
    *,
    name: str,
    client_name: Optional[str],
    manager_id: Optional[str],
    status: str,
    start_date,
    end_date,
    member_ids: list[str],
    organization_id: Optional[str] = None,
    bill_hours: float = 8,
    project_code: Optional[str] = None,
) -> dict:
    project_id = new_uuid()
    project_code = (project_code or "").strip() or next_project_code(db, organization_id)
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO projects (id, project_code, name, client_name, manager_id, organization_id, status, start_date, end_date, bill_hours, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (project_id, project_code, name, client_name, manager_id, organization_id, status, start_date, end_date, bill_hours, now, now),
    )
    for uid in member_ids:
        add_member(db, project_id, uid)
    return get_by_id(db, project_id)


def get_by_id(db: Database, project_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT_PROJECT + " WHERE p.id = ?", (project_id,))


def is_current_member(db: Database, project_id: str, user_id: str) -> bool:
    """Whether `user_id` is currently allowed to log NEW time against
    `project_id` — deliberately narrower than list_projects's `mine` filter
    (which also surfaces *history*, so past entries stay visible after
    someone's unassigned). Used by timesheet_service.save_draft to reject
    entries against a project the caller isn't presently a manager or
    member of, on top of the separate active/archived/completed check."""
    row = db.fetch_one(
        """
        SELECT 1 AS present
        FROM projects p
        WHERE p.id = ?
          AND (
            p.manager_id = ?
            OR EXISTS (SELECT 1 FROM project_members pm WHERE pm.project_id = p.id AND pm.user_id = ?)
          )
        """,
        (project_id, user_id, user_id),
    )
    return bool(row)


def list_projects(
    db: Database,
    *,
    status: Optional[str] = None,
    search: Optional[str] = None,
    member_id: Optional[str] = None,
    include_history: bool = False,
    managed_by: Optional[str] = None,
) -> list[dict]:
    query = _SELECT_PROJECT + " WHERE 1=1"
    params: list = []
    if managed_by:  # only the projects this person manages (a manager never sees other managers' projects)
        query += " AND p.manager_id = ?"
        params.append(managed_by)
    if status:
        query += " AND p.status = ?"
        params.append(status)
    if search:
        query += " AND p.name LIKE ?"
        params.append(f"%{search}%")
    if member_id:
        # Currently assigned (manages it, or is a project member) always
        # counts. `include_history` additionally surfaces projects the
        # caller has logged time against in the past, even if a manager has
        # since unassigned them — for a "my projects" list, not for what
        # they're allowed to log *new* time against (see project_members).
        history_clause = ""
        if include_history:
            history_clause = """
            OR EXISTS (
                SELECT 1 FROM timesheet_entries e
                JOIN timesheets t ON t.id = e.timesheet_id
                WHERE e.project_id = p.id AND t.user_id = ?
            )
            """
        query += f""" AND (
            p.manager_id = ?
            OR EXISTS (SELECT 1 FROM project_members pm WHERE pm.project_id = p.id AND pm.user_id = ?)
            {history_clause}
        )"""
        params.extend([member_id, member_id])
        if include_history:
            params.append(member_id)
    query += " ORDER BY p.created_at DESC"
    return db.fetch_all(query, params)


def update_project(db: Database, project_id: str, fields: dict) -> Optional[dict]:
    if not fields:
        return get_by_id(db, project_id)
    fields = {**fields, "updated_at": utcnow_iso()}
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    params = list(fields.values()) + [project_id]
    db.execute_write(f"UPDATE projects SET {set_clause} WHERE id = ?", params)
    return get_by_id(db, project_id)


def add_member(db: Database, project_id: str, user_id: str) -> None:
    db.execute_write(
        """
        INSERT INTO project_members (id, project_id, user_id, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (new_uuid(), project_id, user_id, utcnow_iso()),
    )


def remove_member(db: Database, project_id: str, user_id: str) -> None:
    db.execute_write(
        "DELETE FROM project_members WHERE project_id = ? AND user_id = ?",
        (project_id, user_id),
    )


def list_members(db: Database, project_id: str) -> list[dict]:
    return db.fetch_all(
        """
        SELECT u.id, u.full_name, u.email, u.role
        FROM project_members pm
        JOIN users u ON u.id = pm.user_id
        WHERE pm.project_id = ?
        """,
        (project_id,),
    )

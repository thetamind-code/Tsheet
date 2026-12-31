"""Raw, parameterized SQL for `timesheets` and `timesheet_entries`."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database
from app.repositories import approval_repo

_SELECT_TIMESHEET = """
    SELECT t.*, u.full_name AS user_name
    FROM timesheets t
    JOIN users u ON u.id = t.user_id
"""


def get_by_id(db: Database, timesheet_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT_TIMESHEET + " WHERE t.id = ?", (timesheet_id,))


def get_by_user_and_week(db: Database, user_id: str, week_start_date) -> Optional[dict]:
    return db.fetch_one(
        _SELECT_TIMESHEET + " WHERE t.user_id = ? AND t.week_start_date = ?",
        (user_id, week_start_date),
    )


def list_for_user(db: Database, user_id: str) -> list[dict]:
    return db.fetch_all(
        _SELECT_TIMESHEET + " WHERE t.user_id = ? ORDER BY t.week_start_date DESC",
        (user_id,),
    )


def list_for_team(
    db: Database,
    manager_id: str,
    *,
    status: Optional[str] = None,
    search: Optional[str] = None,
    exclude_in_approval: bool = True,
) -> list[dict]:
    """The manager's direct reports' timesheets. By default a timesheet that is going through project approvers is left
    out, so nothing that works from this list (e.g. the AI agent's auto-approval) can skip a project's approval levels."""
    query = _SELECT_TIMESHEET + " WHERE u.manager_id = ?"
    params: list = [manager_id]
    if exclude_in_approval:
        approval_repo.ensure_tables(db)
        query += " AND NOT EXISTS (SELECT 1 FROM timesheet_approval_steps s WHERE s.timesheet_id = t.id AND s.status = 'pending')"
    if status:
        query += " AND t.status = ?"
        params.append(status)
    if search:
        query += " AND u.full_name LIKE ?"
        params.append(f"%{search}%")
    query += " ORDER BY t.submitted_at DESC, t.week_start_date DESC"
    return db.fetch_all(query, params)


def get_or_create_draft(db: Database, user_id: str, week_start_date, week_end_date) -> dict:
    existing = get_by_user_and_week(db, user_id, week_start_date)
    if existing:
        return existing
    timesheet_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO timesheets (id, user_id, week_start_date, week_end_date, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, 'draft', ?, ?)
        """,
        (timesheet_id, user_id, week_start_date, week_end_date, now, now),
    )
    return get_by_id(db, timesheet_id)


def replace_entries(db: Database, timesheet_id: str, entries: list[dict]) -> None:
    """Full replace: delete existing rows for this timesheet, insert the new set."""
    db.execute_write("DELETE FROM timesheet_entries WHERE timesheet_id = ?", (timesheet_id,))
    now = utcnow_iso()
    for e in entries:
        db.execute_write(
            """
            INSERT INTO timesheet_entries (
                id, timesheet_id, project_id, task_id, task_name, entry_date, hours, is_overtime, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_uuid(), timesheet_id, e["project_id"], e.get("task_id"), e.get("task_name"),
                e["entry_date"], e["hours"], 1 if e.get("is_overtime") else 0, now, now,
            ),
        )
    db.execute_write(
        "UPDATE timesheets SET updated_at = ? WHERE id = ?",
        (now, timesheet_id),
    )


def list_entries(db: Database, timesheet_id: str) -> list[dict]:
    return db.fetch_all(
        """
        SELECT e.*, p.name AS project_name
        FROM timesheet_entries e
        JOIN projects p ON p.id = e.project_id
        WHERE e.timesheet_id = ?
        ORDER BY e.entry_date ASC
        """,
        (timesheet_id,),
    )


def set_employee_comment(db: Database, timesheet_id: str, comment: Optional[str]) -> None:
    db.execute_write(
        "UPDATE timesheets SET employee_comment = ?, updated_at = ? WHERE id = ?",
        (comment, utcnow_iso(), timesheet_id),
    )


def submit(db: Database, timesheet_id: str) -> dict:
    now = utcnow_iso()
    db.execute_write(
        """
        UPDATE timesheets
        SET status = 'submitted', submitted_at = ?, updated_at = ?,
            reviewed_at = NULL, reviewed_by = NULL, rejection_reason = NULL
        WHERE id = ?
        """,
        (now, now, timesheet_id),
    )
    return get_by_id(db, timesheet_id)


def approve(db: Database, timesheet_id: str, reviewer_id: str, comment: Optional[str]) -> dict:
    now = utcnow_iso()
    db.execute_write(
        """
        UPDATE timesheets
        SET status = 'approved', reviewed_at = ?, reviewed_by = ?, manager_comment = ?, updated_at = ?
        WHERE id = ?
        """,
        (now, reviewer_id, comment, now, timesheet_id),
    )
    return get_by_id(db, timesheet_id)


def reject(db: Database, timesheet_id: str, reviewer_id: str, reason: str) -> dict:
    now = utcnow_iso()
    db.execute_write(
        """
        UPDATE timesheets
        SET status = 'rejected', reviewed_at = ?, reviewed_by = ?, rejection_reason = ?, updated_at = ?
        WHERE id = ?
        """,
        (now, reviewer_id, reason, now, timesheet_id),
    )
    return get_by_id(db, timesheet_id)


# ------------------------------- Reporting -------------------------------

def total_hours_for_entries(db: Database, timesheet_id: str) -> float:
    row = db.fetch_one(
        "SELECT COALESCE(SUM(hours), 0) AS total FROM timesheet_entries WHERE timesheet_id = ?",
        (timesheet_id,),
    )
    return float(row["total"]) if row else 0.0


def hours_by_project(db: Database, user_id: str, start_date, end_date) -> list[dict]:
    return db.fetch_all(
        """
        SELECT p.id AS project_id, p.name AS project_name, SUM(e.hours) AS hours
        FROM timesheet_entries e
        JOIN timesheets t ON t.id = e.timesheet_id
        JOIN projects p ON p.id = e.project_id
        WHERE t.user_id = ? AND e.entry_date BETWEEN ? AND ?
        GROUP BY p.id, p.name
        ORDER BY hours DESC
        """,
        (user_id, start_date, end_date),
    )


def hours_by_week(db: Database, user_id: str, weeks: int = 8) -> list[dict]:
    return db.fetch_all(
        """
        SELECT t.week_start_date, t.status, COALESCE(SUM(e.hours), 0) AS hours
        FROM timesheets t
        LEFT JOIN timesheet_entries e ON e.timesheet_id = t.id
        WHERE t.user_id = ?
        GROUP BY t.id, t.week_start_date, t.status
        ORDER BY t.week_start_date DESC
        LIMIT ?
        """,
        (user_id, weeks),
    )


def _approver_scope(db: Database, manager_id: str, ts_alias: str = "t", user_alias: str = "u") -> tuple[str, tuple]:
    """SQL for 'this person's team': people who report to them, plus timesheets whose project-approval chain names them."""
    approval_repo.ensure_tables(db)
    sql = (
        f"({user_alias}.manager_id = ? OR {ts_alias}.id IN "
        "(SELECT timesheet_id FROM timesheet_approval_steps WHERE approver_ids LIKE ?))"
    )
    return sql, (manager_id, f'%"{manager_id}"%')


def team_hours_by_project(db: Database, manager_id: str, start_date, end_date) -> list[dict]:
    """Same shape as hours_by_project, aggregated across everyone the manager manages (or approves for)."""
    scope, sp = _approver_scope(db, manager_id)
    return db.fetch_all(
        f"""
        SELECT p.id AS project_id, p.name AS project_name, SUM(e.hours) AS hours
        FROM timesheet_entries e
        JOIN timesheets t ON t.id = e.timesheet_id
        JOIN projects p ON p.id = e.project_id
        JOIN users u ON u.id = t.user_id
        WHERE {scope} AND e.entry_date BETWEEN ? AND ?
        GROUP BY p.id, p.name
        ORDER BY hours DESC
        """,
        (*sp, start_date, end_date),
    )


def team_hours_by_week(db: Database, manager_id: str, weeks: int = 8) -> list[dict]:
    """Per-week totals across the whole team, since a single timesheet 'status'
    doesn't mean anything once multiple people's weeks are combined — instead
    this reports how much of the team's logged hours for that week have
    cleared approval."""
    scope, sp = _approver_scope(db, manager_id)
    return db.fetch_all(
        f"""
        SELECT
            t.week_start_date,
            COALESCE(SUM(e.hours), 0) AS hours,
            COALESCE(SUM(CASE WHEN t.status = 'approved' THEN e.hours ELSE 0 END), 0) AS approved_hours
        FROM timesheets t
        JOIN users u ON u.id = t.user_id
        LEFT JOIN timesheet_entries e ON e.timesheet_id = t.id
        WHERE {scope}
        GROUP BY t.week_start_date
        ORDER BY t.week_start_date DESC
        LIMIT ?
        """,
        (*sp, weeks),
    )


def team_summary(db: Database, manager_id: str) -> dict:
    scope, sp = _approver_scope(db, manager_id)
    scope2, sp2 = _approver_scope(db, manager_id, "t2", "u2")
    row = db.fetch_one(
        f"""
        SELECT
            COALESCE(SUM(CASE WHEN t.status = 'submitted' THEN 1 ELSE 0 END), 0) AS pending,
            COALESCE(SUM(CASE WHEN t.status = 'approved' THEN 1 ELSE 0 END), 0) AS approved,
            COALESCE(SUM(CASE WHEN t.status = 'rejected' THEN 1 ELSE 0 END), 0) AS rejected,
            COALESCE((
                SELECT SUM(e.hours)
                FROM timesheet_entries e
                JOIN timesheets t2 ON t2.id = e.timesheet_id
                JOIN users u2 ON u2.id = t2.user_id
                WHERE {scope2}
            ), 0) AS team_hours
        FROM timesheets t
        JOIN users u ON u.id = t.user_id
        WHERE {scope}
        """,
        (*sp2, *sp),
    )
    return row or {"pending": 0, "approved": 0, "rejected": 0, "team_hours": 0}


# ---- helpers used when assignments create / clear timesheet hours -----------

def get_entry(db: Database, timesheet_id: str, project_id: str, entry_date) -> Optional[dict]:
    return db.fetch_one(
        "SELECT id FROM timesheet_entries WHERE timesheet_id = ? AND project_id = ? AND entry_date = ?",
        (timesheet_id, project_id, str(entry_date)[:10]),
    )


def add_entry(db: Database, timesheet_id: str, project_id: str, entry_date, hours: float) -> None:
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO timesheet_entries (id, timesheet_id, project_id, task_name, entry_date, hours, created_at, updated_at)
        VALUES (?, ?, ?, NULL, ?, ?, ?, ?)
        """,
        (new_uuid(), timesheet_id, project_id, str(entry_date)[:10], hours, now, now),
    )
    db.execute_write("UPDATE timesheets SET updated_at = ? WHERE id = ?", (now, timesheet_id))


def list_editable_entries(db: Database, user_id: str, project_id: str, start, end) -> list[dict]:
    """A user's entries on a project between two dates, in timesheets that can still be edited."""
    return db.fetch_all(
        """
        SELECT e.id, e.timesheet_id, e.entry_date
        FROM timesheet_entries e
        JOIN timesheets t ON t.id = e.timesheet_id
        WHERE t.user_id = ? AND e.project_id = ? AND e.entry_date >= ? AND e.entry_date <= ?
          AND t.status IN ('draft', 'rejected')
        """,
        (user_id, project_id, str(start)[:10], str(end)[:10]),
    )


def delete_entry(db: Database, entry_id: str) -> None:
    db.execute_write("DELETE FROM timesheet_entries WHERE id = ?", (entry_id,))


def delete_if_blank_draft(db: Database, timesheet_id: str) -> None:
    """Remove a draft timesheet that has no hours and no comment left."""
    db.execute_write(
        """
        DELETE FROM timesheets
        WHERE id = ? AND status = 'draft'
          AND (employee_comment IS NULL OR employee_comment = '')
          AND NOT EXISTS (SELECT 1 FROM timesheet_entries e WHERE e.timesheet_id = timesheets.id)
        """,
        (timesheet_id,),
    )


# ---- reopening an approved timesheet / seeing indirect reports ---------------

def manager_map(db: Database) -> dict[str, Optional[str]]:
    """user id -> the id of who they report to (None if nobody)."""
    return {r["id"]: r["manager_id"] for r in db.fetch_all("SELECT id, manager_id FROM users")}


def list_for_users(db: Database, user_ids: list[str], *, status: Optional[str] = None, search: Optional[str] = None) -> list[dict]:
    if not user_ids:
        return []
    marks = ",".join("?" for _ in user_ids)
    query = _SELECT_TIMESHEET + f" WHERE t.user_id IN ({marks})"
    params: list = list(user_ids)
    if status:
        query += " AND t.status = ?"
        params.append(status)
    if search:
        query += " AND u.full_name LIKE ?"
        params.append(f"%{search}%")
    return db.fetch_all(query, params)


def reopen(db: Database, timesheet_id: str) -> dict:
    """Approved -> draft again, so the employee can edit and resubmit."""
    now = utcnow_iso()
    db.execute_write(
        """
        UPDATE timesheets
        SET status = 'draft', submitted_at = NULL, reviewed_at = NULL, reviewed_by = NULL,
            rejection_reason = NULL, manager_comment = NULL, updated_at = ?
        WHERE id = ?
        """,
        (now, timesheet_id),
    )
    return get_by_id(db, timesheet_id)

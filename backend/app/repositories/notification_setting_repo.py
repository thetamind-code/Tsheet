"""Raw, parameterized SQL for notification settings, the reminder log, and the queries behind the reminder checks."""
import json
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

# ------------------------------- settings ------------------------------------

def get(db: Database, scope: str, type_key: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM notification_settings WHERE scope = ? AND type_key = ?", (scope, type_key))


def list_scope(db: Database, scope: str) -> dict[str, dict]:
    rows = db.fetch_all("SELECT * FROM notification_settings WHERE scope = ?", (scope,))
    return {r["type_key"]: r for r in rows}


def upsert(db: Database, *, scope: str, type_key: str, enabled: bool, email_enabled: bool, params: dict, updated_by: Optional[str]) -> None:
    now = utcnow_iso()
    blob = json.dumps(params)
    if get(db, scope, type_key):
        db.execute_write(
            "UPDATE notification_settings SET enabled = ?, email_enabled = ?, params = ?, updated_by = ?, updated_at = ? "
            "WHERE scope = ? AND type_key = ?",
            (enabled, email_enabled, blob, updated_by, now, scope, type_key),
        )
    else:
        db.execute_write(
            "INSERT INTO notification_settings (id, scope, type_key, enabled, email_enabled, params, updated_by, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_uuid(), scope, type_key, enabled, email_enabled, blob, updated_by, now, now),
        )


def delete(db: Database, scope: str, type_key: str) -> None:
    db.execute_write("DELETE FROM notification_settings WHERE scope = ? AND type_key = ?", (scope, type_key))


def list_organizations(db: Database) -> list[dict]:
    return db.fetch_all("SELECT id, name FROM organizations ORDER BY name")


# ------------------------------ reminder log ---------------------------------

def get_log(db: Database, type_key: str, subject_key: str, user_id: str) -> Optional[dict]:
    return db.fetch_one(
        "SELECT * FROM notification_log WHERE type_key = ? AND subject_key = ? AND user_id = ?",
        (type_key, subject_key, user_id),
    )


def bump_log(db: Database, type_key: str, subject_key: str, user_id: str) -> None:
    now = utcnow_iso()
    row = get_log(db, type_key, subject_key, user_id)
    if row:
        db.execute_write(
            "UPDATE notification_log SET send_count = send_count + 1, last_sent_at = ? WHERE id = ?", (now, row["id"])
        )
    else:
        db.execute_write(
            "INSERT INTO notification_log (id, type_key, subject_key, user_id, send_count, last_sent_at) VALUES (?, ?, ?, ?, 1, ?)",
            (new_uuid(), type_key, subject_key, user_id, now),
        )


def purge_log(db: Database, older_than_iso: str) -> None:
    db.execute_write("DELETE FROM notification_log WHERE last_sent_at < ?", (older_than_iso,))


# ------------------------- queries behind the reminders -----------------------

def overdue_timesheets(db: Database, *, ended_before: date, ended_since: date) -> list[dict]:
    """Drafts (or rejected ones awaiting a resubmit) for weeks that ended inside the look-back window."""
    return db.fetch_all(
        """
        SELECT t.id, t.user_id, t.status, t.week_start_date, t.week_end_date, u.full_name, u.email, u.manager_id
        FROM timesheets t JOIN users u ON u.id = t.user_id
        WHERE t.status IN ('draft', 'rejected') AND t.week_end_date < ? AND t.week_end_date >= ? AND u.role <> 'admin'
        """,
        (ended_before.isoformat(), ended_since.isoformat()),
    )


def submitted_timesheets(db: Database) -> list[dict]:
    return db.fetch_all(
        """
        SELECT t.id, t.user_id, t.week_start_date, t.submitted_at, u.full_name, u.manager_id
        FROM timesheets t JOIN users u ON u.id = t.user_id
        WHERE t.status = 'submitted' AND t.submitted_at IS NOT NULL
        """
    )


def overdue_tasks(db: Database, today: date) -> list[dict]:
    return db.fetch_all(
        """
        SELECT t.id, t.name, t.owner_id, t.due_date, t.is_milestone, p.name AS project_name, p.status AS project_status
        FROM project_tasks t JOIN projects p ON p.id = t.project_id
        WHERE t.owner_id IS NOT NULL AND t.due_date IS NOT NULL AND t.due_date < ?
          AND t.status IN ('todo', 'in_progress', 'blocked') AND p.status = 'active'
        """,
        (today.isoformat(),),
    )

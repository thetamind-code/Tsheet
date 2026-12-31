"""Raw SQL for project approvers (`project_approvers`) and a timesheet's approval steps (`timesheet_approval_steps`).

Both tables are created on first use (CREATE TABLE IF NOT EXISTS), so there is nothing to migrate.

* project_approvers: who approves a project's hours at each level (level 1 first, then 2, ...). Any one person at a level
  is enough for that level.
* timesheet_approval_steps: when a timesheet is submitted, the chain is copied here (one row per project per level), so
  changing a project's approvers later never disturbs a timesheet that is already in flight. `approver_ids` is a JSON list.
  A step with project_id NULL is the "reporting manager" step for projects that have no approvers of their own.
"""
import json
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_ready = False

_SQLITE = [
    """CREATE TABLE IF NOT EXISTS project_approvers (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE, level INTEGER NOT NULL,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, created_at TEXT NOT NULL,
        UNIQUE (project_id, level, user_id))""",
    "CREATE INDEX IF NOT EXISTS idx_project_approvers_user ON project_approvers (user_id)",
    """CREATE TABLE IF NOT EXISTS timesheet_approval_steps (
        id TEXT PRIMARY KEY, timesheet_id TEXT NOT NULL REFERENCES timesheets(id) ON DELETE CASCADE,
        project_id TEXT REFERENCES projects(id) ON DELETE CASCADE, level INTEGER NOT NULL, approver_ids TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', acted_by TEXT, acted_at TEXT, comment TEXT, created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_tas_timesheet ON timesheet_approval_steps (timesheet_id)",
]

_MYSQL = [
    """CREATE TABLE IF NOT EXISTS project_approvers (
        id CHAR(36) NOT NULL, project_id CHAR(36) NOT NULL, level INT NOT NULL, user_id CHAR(36) NOT NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY (id),
        UNIQUE KEY uq_project_approvers (project_id, level, user_id), KEY idx_project_approvers_user (user_id),
        CONSTRAINT fk_project_approvers_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
        CONSTRAINT fk_project_approvers_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS timesheet_approval_steps (
        id CHAR(36) NOT NULL, timesheet_id CHAR(36) NOT NULL, project_id CHAR(36) NULL, level INT NOT NULL,
        approver_ids TEXT NOT NULL, status VARCHAR(12) NOT NULL DEFAULT 'pending', acted_by CHAR(36) NULL,
        acted_at DATETIME(6) NULL, comment TEXT NULL, created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id), KEY idx_tas_timesheet (timesheet_id),
        CONSTRAINT fk_tas_timesheet FOREIGN KEY (timesheet_id) REFERENCES timesheets (id) ON DELETE CASCADE ON UPDATE CASCADE,
        CONSTRAINT fk_tas_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
]


def ensure_tables(db: Database) -> None:
    global _ready
    if _ready:
        return
    for ddl in (_MYSQL if db.engine == "mysql" else _SQLITE):
        db.execute(ddl)
    _ready = True


# ------------------------------- project approvers -------------------------------

def get_levels(db: Database, project_id: str) -> list[list[dict]]:
    """[[{id, full_name, email}, ...] for level 1, [...] for level 2, ...]"""
    ensure_tables(db)
    rows = db.fetch_all(
        """SELECT pa.level, u.id, u.full_name, u.email FROM project_approvers pa JOIN users u ON u.id = pa.user_id
           WHERE pa.project_id = ? ORDER BY pa.level, u.full_name""",
        (project_id,),
    )
    levels: dict[int, list[dict]] = {}
    for r in rows:
        levels.setdefault(int(r["level"]), []).append({"id": r["id"], "full_name": r["full_name"], "email": r["email"]})
    return [levels[k] for k in sorted(levels)]


def level_user_ids(db: Database, project_ids: list[str]) -> dict[str, list[list[str]]]:
    """{project_id: [[user ids at level 1], [level 2], ...]} for the projects that have approvers."""
    ensure_tables(db)
    if not project_ids:
        return {}
    marks = ",".join("?" for _ in project_ids)
    rows = db.fetch_all(
        f"SELECT project_id, level, user_id FROM project_approvers WHERE project_id IN ({marks}) ORDER BY level",
        tuple(project_ids),
    )
    grouped: dict[str, dict[int, list[str]]] = {}
    for r in rows:
        grouped.setdefault(r["project_id"], {}).setdefault(int(r["level"]), []).append(r["user_id"])
    return {pid: [lv[k] for k in sorted(lv)] for pid, lv in grouped.items()}


def set_levels(db: Database, project_id: str, levels: list[list[str]]) -> None:
    ensure_tables(db)
    db.execute_write("DELETE FROM project_approvers WHERE project_id = ?", (project_id,))
    now = utcnow_iso()
    for i, user_ids in enumerate(levels, start=1):
        for uid in user_ids:
            db.execute_write(
                "INSERT INTO project_approvers (id, project_id, level, user_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (new_uuid(), project_id, i, uid, now),
            )


def projects_with_approver(db: Database, user_id: str) -> list[str]:
    ensure_tables(db)
    return [r["project_id"] for r in db.fetch_all("SELECT DISTINCT project_id FROM project_approvers WHERE user_id = ?", (user_id,))]


# ------------------------------- a timesheet's steps -------------------------------

def _row(r: dict) -> dict:
    r = dict(r)
    r["approver_ids"] = json.loads(r["approver_ids"] or "[]")
    return r


def list_steps(db: Database, timesheet_id: str) -> list[dict]:
    ensure_tables(db)
    rows = db.fetch_all(
        """SELECT s.*, p.name AS project_name, u.full_name AS acted_by_name
           FROM timesheet_approval_steps s
           LEFT JOIN projects p ON p.id = s.project_id
           LEFT JOIN users u ON u.id = s.acted_by
           WHERE s.timesheet_id = ? ORDER BY (s.project_id IS NULL), p.name, s.level""",
        (timesheet_id,),
    )
    return [_row(r) for r in rows]


def has_steps(db: Database, timesheet_id: str) -> bool:
    ensure_tables(db)
    return db.fetch_one("SELECT 1 AS x FROM timesheet_approval_steps WHERE timesheet_id = ?", (timesheet_id,)) is not None


def replace_steps(db: Database, timesheet_id: str, steps: list[dict]) -> None:
    """steps: [{project_id | None, level, approver_ids, status}]"""
    clear_steps(db, timesheet_id)
    now = utcnow_iso()
    for s in steps:
        db.execute_write(
            """INSERT INTO timesheet_approval_steps (id, timesheet_id, project_id, level, approver_ids, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (new_uuid(), timesheet_id, s.get("project_id"), s["level"], json.dumps(s["approver_ids"]), s.get("status", "pending"), now),
        )


def clear_steps(db: Database, timesheet_id: str) -> None:
    ensure_tables(db)
    db.execute_write("DELETE FROM timesheet_approval_steps WHERE timesheet_id = ?", (timesheet_id,))


def set_step_status(db: Database, step_id: str, status: str, acted_by: Optional[str] = None, comment: Optional[str] = None) -> None:
    db.execute_write(
        "UPDATE timesheet_approval_steps SET status = ?, acted_by = ?, acted_at = ?, comment = ? WHERE id = ?",
        (status, acted_by, utcnow_iso() if acted_by else None, comment, step_id),
    )


def cancel_pending(db: Database, timesheet_id: str) -> None:
    db.execute_write(
        "UPDATE timesheet_approval_steps SET status = 'cancelled' WHERE timesheet_id = ? AND status = 'pending'", (timesheet_id,)
    )


def timesheet_ids_for_approvers(db: Database, user_ids: list[str]) -> list[str]:
    """Timesheets whose approval chain names any of these people (in any level, whatever its state)."""
    ensure_tables(db)
    if not user_ids:
        return []
    like = " OR ".join("approver_ids LIKE ?" for _ in user_ids)
    rows = db.fetch_all(
        f"SELECT DISTINCT timesheet_id FROM timesheet_approval_steps WHERE {like}", tuple(f'%"{u}"%' for u in user_ids)
    )
    return [r["timesheet_id"] for r in rows]


def has_pending_steps(db: Database, timesheet_id: str) -> bool:
    ensure_tables(db)
    return db.fetch_one(
        "SELECT 1 AS x FROM timesheet_approval_steps WHERE timesheet_id = ? AND status = 'pending'", (timesheet_id,)
    ) is not None

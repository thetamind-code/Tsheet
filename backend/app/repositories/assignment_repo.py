"""Raw, parameterized SQL for `project_assignments`."""
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database
from app.repositories import code_seq

_SELECT = """
    SELECT a.id, a.assignment_code, a.project_id, p.name AS project_name, a.user_id, u.full_name AS user_name, u.email AS user_email,
           a.role_id, r.name AS role_name, a.bill_code_id, b.code AS bill_code, a.bill_rate,
           a.start_date, a.end_date, a.created_at
    FROM project_assignments a
    JOIN projects p ON p.id = a.project_id
    JOIN users u ON u.id = a.user_id
    JOIN roles r ON r.id = a.role_id
    JOIN bill_codes b ON b.id = a.bill_code_id
"""


def list_assignments(db: Database, project_id: Optional[str] = None, organization_id: Optional[str] = None) -> list[dict]:
    query, params = _SELECT + " WHERE 1 = 1", []
    if project_id:
        query += " AND a.project_id = ?"
        params.append(project_id)
    if organization_id:
        query += " AND p.organization_id = ?"
        params.append(organization_id)
    return db.fetch_all(query + " ORDER BY a.start_date DESC, u.full_name", tuple(params))


def list_for_manager(db: Database, manager_id: str) -> list[dict]:
    """Assignments on the projects this person manages."""
    return db.fetch_all(
        _SELECT + " WHERE p.manager_id = ? ORDER BY p.name, a.start_date, u.full_name", (manager_id,)
    )


def get_assignment(db: Database, assignment_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE a.id = ?", (assignment_id,))


def has_overlap(db: Database, project_id: str, user_id: str, start: date, end: date) -> bool:
    row = db.fetch_one(
        """
        SELECT 1 AS present FROM project_assignments
        WHERE project_id = ? AND user_id = ? AND start_date <= ? AND end_date >= ?
        """,
        (project_id, user_id, end.isoformat(), start.isoformat()),
    )
    return bool(row)


ASSIGNMENT_PREFIX = "ASN-"


def next_assignment_code(db: Database, organization_id: Optional[str] = None) -> str:
    """The next free ASN-ABC-0001 style code (ASN-0001 without an organization code)."""
    return code_seq.next_code(db, "project_assignments", "assignment_code", ASSIGNMENT_PREFIX, organization_id)


def create(
    db: Database,
    *,
    project_id: str,
    user_id: str,
    role_id: str,
    bill_code_id: str,
    bill_rate: float,
    start_date: date,
    end_date: date,
    organization_id: Optional[str] = None,
) -> dict:
    assignment_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO project_assignments
            (id, assignment_code, project_id, user_id, role_id, bill_code_id, bill_rate, start_date, end_date, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (assignment_id, next_assignment_code(db, organization_id), project_id, user_id, role_id, bill_code_id, bill_rate, start_date.isoformat(), end_date.isoformat(), now, now),
    )
    return get_assignment(db, assignment_id)


def delete(db: Database, assignment_id: str) -> None:
    db.execute_write("DELETE FROM project_assignments WHERE id = ?", (assignment_id,))


def count_for_user_project(db: Database, project_id: str, user_id: str) -> int:
    row = db.fetch_one(
        "SELECT COUNT(*) AS n FROM project_assignments WHERE project_id = ? AND user_id = ?", (project_id, user_id)
    )
    return int(row["n"]) if row else 0


def count_for_role(db: Database, role_id: str) -> int:
    row = db.fetch_one("SELECT COUNT(*) AS n FROM project_assignments WHERE role_id = ?", (role_id,))
    return int(row["n"]) if row else 0


def count_for_project_bill_code(db: Database, project_id: str, bill_code_id: str) -> int:
    row = db.fetch_one(
        "SELECT COUNT(*) AS n FROM project_assignments WHERE project_id = ? AND bill_code_id = ?",
        (project_id, bill_code_id),
    )
    return int(row["n"]) if row else 0


def latest_end_for_project(db: Database, project_id: str) -> Optional[str]:
    row = db.fetch_one("SELECT MAX(end_date) AS d FROM project_assignments WHERE project_id = ?", (project_id,))
    return str(row["d"]) if row and row["d"] else None


def is_member(db: Database, project_id: str, user_id: str) -> bool:
    return bool(
        db.fetch_one("SELECT 1 AS present FROM project_members WHERE project_id = ? AND user_id = ?", (project_id, user_id))
    )


def list_for_user(db: Database, user_id: str) -> list[dict]:
    return db.fetch_all(_SELECT + " WHERE a.user_id = ? ORDER BY a.start_date, p.name", (user_id,))


def covering(db: Database, project_id: str, user_id: str, on: date) -> Optional[dict]:
    """The user's assignment on this project that includes `on` (inclusive), if any."""
    return db.fetch_one(
        """
        SELECT id FROM project_assignments
        WHERE project_id = ? AND user_id = ? AND start_date <= ? AND end_date >= ?
        """,
        (project_id, user_id, on.isoformat(), on.isoformat()),
    )


def logged_hours_by_project(db: Database, user_id: str) -> dict[str, float]:
    rows = db.fetch_all(
        """
        SELECT e.project_id, SUM(e.hours) AS hours
        FROM timesheet_entries e
        JOIN timesheets t ON t.id = e.timesheet_id
        WHERE t.user_id = ?
        GROUP BY e.project_id
        """,
        (user_id,),
    )
    return {r["project_id"]: float(r["hours"] or 0) for r in rows}


def overtime_codes_for_user(db: Database, user_id: str) -> dict[str, dict]:
    """project_id -> overtime settings (percent, rate) available to this user on it, via the bill code their
    assignment(s) use. Only projects whose bill code has overtime enabled are returned."""
    rows = db.fetch_all(
        """
        SELECT a.project_id, pb.overtime_percent AS percent, a.bill_rate AS base, a.start_date
        FROM project_assignments a
        JOIN project_bill_codes pb ON pb.project_id = a.project_id AND pb.bill_code_id = a.bill_code_id
        WHERE a.user_id = ? AND pb.overtime_enabled = 1 AND pb.overtime_percent IS NOT NULL
        ORDER BY a.start_date
        """,
        (user_id,),
    )
    return {r["project_id"]: {"percent": float(r["percent"]), "rate": round(float(r["base"] or 0) * float(r["percent"]) / 100, 2)} for r in rows}  # latest assignment wins


def project_details(db: Database, project_ids: list[str]) -> dict[str, dict]:
    if not project_ids:
        return {}
    marks = ",".join("?" for _ in project_ids)
    rows = db.fetch_all(
        f"""
        SELECT p.id, p.name, p.client_name, p.status, p.bill_hours, u.full_name AS manager_name
        FROM projects p LEFT JOIN users u ON u.id = p.manager_id
        WHERE p.id IN ({marks})
        """,
        tuple(project_ids),
    )
    return {r["id"]: r for r in rows}

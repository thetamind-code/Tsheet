"""Raw, parameterized SQL for `project_bill_codes` (bill codes attached to a
project, each with a project-specific rate)."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


def list_for_project(db: Database, project_id: str) -> list[dict]:
    return db.fetch_all(
        """
        SELECT pbc.bill_code_id, pbc.bill_rate, pbc.role_id, r.name AS role_name,
               pbc.overtime_enabled, pbc.overtime_percent,
               b.code, b.description, b.is_active, b.bill_type
        FROM project_bill_codes pbc
        JOIN bill_codes b ON b.id = pbc.bill_code_id
        LEFT JOIN roles r ON r.id = pbc.role_id
        WHERE pbc.project_id = ?
        ORDER BY b.code
        """,
        (project_id,),
    )


def get_assignment_for_bill_code(db: Database, bill_code_id: str) -> Optional[dict]:
    """The project (if any) this bill code is already attached to."""
    return db.fetch_one(
        """
        SELECT pbc.*, p.name AS project_name
        FROM project_bill_codes pbc
        JOIN projects p ON p.id = pbc.project_id
        WHERE pbc.bill_code_id = ?
        """,
        (bill_code_id,),
    )


def list_available(db: Database, include_project_id: Optional[str] = None) -> list[dict]:
    """Active bill codes not attached to any project (plus, when editing,
    the ones already on `include_project_id`)."""
    return db.fetch_all(
        """
        SELECT b.*, pbc.project_id AS project_id
        FROM bill_codes b
        LEFT JOIN project_bill_codes pbc ON pbc.bill_code_id = b.id
        WHERE (b.is_active = 1 AND pbc.id IS NULL) OR pbc.project_id = ?
        ORDER BY b.code
        """,
        (include_project_id or "",),
    )


def get_for_project_role(db: Database, project_id: str, role_id: str) -> Optional[dict]:
    """The bill code (and rate) mapped to `role_id` on this project, if any."""
    return db.fetch_one(
        """
        SELECT pbc.bill_code_id, pbc.bill_rate, b.code
        FROM project_bill_codes pbc
        JOIN bill_codes b ON b.id = pbc.bill_code_id
        WHERE pbc.project_id = ? AND pbc.role_id = ?
        """,
        (project_id, role_id),
    )


def add(
    db: Database, *, project_id: str, bill_code_id: str, bill_rate: float, role_id: Optional[str] = None,
    overtime_enabled: bool = False, overtime_percent: Optional[float] = None,
) -> None:
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO project_bill_codes (id, project_id, bill_code_id, bill_rate, role_id, overtime_enabled, overtime_percent, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (new_uuid(), project_id, bill_code_id, bill_rate, role_id, 1 if overtime_enabled else 0, overtime_percent, now, now),
    )


_KEEP = object()  # "leave the overtime settings as they are"


def update_rate(
    db: Database, *, project_id: str, bill_code_id: str, bill_rate: float, role_id: Optional[str] = None,
    overtime_enabled=_KEEP, overtime_percent: Optional[float] = None,
) -> None:
    if overtime_enabled is _KEEP:
        db.execute_write(
            "UPDATE project_bill_codes SET bill_rate = ?, role_id = ?, updated_at = ? WHERE project_id = ? AND bill_code_id = ?",
            (bill_rate, role_id, utcnow_iso(), project_id, bill_code_id),
        )
    else:
        db.execute_write(
            "UPDATE project_bill_codes SET bill_rate = ?, role_id = ?, overtime_enabled = ?, overtime_percent = ?, updated_at = ? "
            "WHERE project_id = ? AND bill_code_id = ?",
            (bill_rate, role_id, 1 if overtime_enabled else 0, overtime_percent, utcnow_iso(), project_id, bill_code_id),
        )


def remove(db: Database, *, project_id: str, bill_code_id: str) -> None:
    db.execute_write(
        "DELETE FROM project_bill_codes WHERE project_id = ? AND bill_code_id = ?", (project_id, bill_code_id)
    )

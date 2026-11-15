"""Raw, parameterized SQL for the `bill_codes` table."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


# Each bill code belongs to at most one project (project_bill_codes.bill_code_id is UNIQUE),
# so a LEFT JOIN gives every code its project (NULL = not assigned to any project yet).
_SELECT = (
    "SELECT bc.*, pb.project_id AS project_id, pb.bill_rate AS bill_rate, p.name AS project_name, o.name AS organization_name "
    "FROM bill_codes bc "
    "LEFT JOIN organizations o ON o.id = bc.organization_id "
    "LEFT JOIN project_bill_codes pb ON pb.bill_code_id = bc.id "
    "LEFT JOIN projects p ON p.id = pb.project_id "
)


def list_bill_codes(db: Database) -> list[dict]:
    return db.fetch_all(_SELECT + "ORDER BY bc.code")


def get_bill_code(db: Database, bill_code_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + "WHERE bc.id = ?", (bill_code_id,))


def get_by_code_ci(db: Database, code: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM bill_codes WHERE LOWER(code) = LOWER(?)", (code,))


def create_bill_code(
    db: Database, *, code: str, description: Optional[str], is_active: bool, bill_type: str = "billable",
    organization_id: Optional[str] = None, created_by: Optional[str] = None,
) -> dict:
    bill_code_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        "INSERT INTO bill_codes (id, code, description, is_active, bill_type, organization_id, created_by, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (bill_code_id, code, description, is_active, bill_type, organization_id, created_by, now, now),
    )
    return get_bill_code(db, bill_code_id)


def update_bill_code(db: Database, bill_code_id: str, fields: dict) -> Optional[dict]:
    if not fields:
        return get_bill_code(db, bill_code_id)
    fields = {**fields, "updated_at": utcnow_iso()}
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    db.execute_write(f"UPDATE bill_codes SET {set_clause} WHERE id = ?", list(fields.values()) + [bill_code_id])
    return get_bill_code(db, bill_code_id)

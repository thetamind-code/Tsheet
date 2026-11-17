"""Raw, parameterized SQL for the `organizations` table."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_SELECT = """
    SELECT o.*, (SELECT COUNT(*) FROM projects p WHERE p.organization_id = o.id) AS project_count
    FROM organizations o
"""


def list_organizations(db: Database) -> list[dict]:
    return db.fetch_all(_SELECT + " ORDER BY o.name")


def get_organization(db: Database, organization_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE o.id = ?", (organization_id,))


def get_by_name_ci(db: Database, name: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM organizations WHERE LOWER(name) = LOWER(?)", (name,))


def get_by_code_ci(db: Database, code: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM organizations WHERE LOWER(code) = LOWER(?)", (code,))


def create_organization(db: Database, *, name: str, description: Optional[str], is_active: bool, code: Optional[str] = None) -> dict:
    organization_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        "INSERT INTO organizations (id, name, code, description, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (organization_id, name, code, description, is_active, now, now),
    )
    return get_organization(db, organization_id)


def update_organization(db: Database, organization_id: str, fields: dict) -> Optional[dict]:
    if not fields:
        return get_organization(db, organization_id)
    fields = {**fields, "updated_at": utcnow_iso()}
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    db.execute_write(f"UPDATE organizations SET {set_clause} WHERE id = ?", list(fields.values()) + [organization_id])
    return get_organization(db, organization_id)

"""Raw, parameterized SQL for the `roles` table (and users.role_id)."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


def list_roles(db: Database) -> list[dict]:
    return db.fetch_all(
        """
        SELECT r.*, (SELECT COUNT(*) FROM users u WHERE u.role_id = r.id) AS user_count, o.name AS organization_name
        FROM roles r LEFT JOIN organizations o ON o.id = r.organization_id
        ORDER BY r.name
        """
    )


def get_role(db: Database, role_id: str) -> Optional[dict]:
    return db.fetch_one(
        """
        SELECT r.*, (SELECT COUNT(*) FROM users u WHERE u.role_id = r.id) AS user_count, o.name AS organization_name
        FROM roles r LEFT JOIN organizations o ON o.id = r.organization_id WHERE r.id = ?
        """,
        (role_id,),
    )


def get_role_by_name_ci(db: Database, name: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM roles WHERE LOWER(name) = LOWER(?)", (name,))


POSITION_PREFIX = "POS-"


def next_position_code(db: Database) -> str:
    """The next free POS-0001 style code: one past the highest number already used."""
    top = 0
    for r in db.fetch_all("SELECT position_code FROM roles WHERE position_code LIKE ?", (POSITION_PREFIX + "%",)):
        tail = (r["position_code"] or "")[len(POSITION_PREFIX):]
        if tail.isdigit():
            top = max(top, int(tail))
    return f"{POSITION_PREFIX}{top + 1:04d}"


def get_by_position_code(db: Database, position_code: str) -> Optional[dict]:
    return db.fetch_one("SELECT id FROM roles WHERE LOWER(position_code) = LOWER(?)", (position_code,))


def create_role(
    db: Database, *, name: str, description: Optional[str], base_role: str, organization_id: Optional[str] = None,
    created_by: Optional[str] = None, position_code: Optional[str] = None,
) -> dict:
    role_id = new_uuid()
    now = utcnow_iso()
    position_code = (position_code or "").strip() or next_position_code(db)
    db.execute_write(
        "INSERT INTO roles (id, name, position_code, description, base_role, organization_id, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (role_id, name, position_code, description, base_role, organization_id, created_by, now, now),
    )
    return get_role(db, role_id)


def set_organization(db: Database, role_id: str, organization_id: Optional[str]) -> Optional[dict]:
    db.execute_write("UPDATE roles SET organization_id = ?, updated_at = ? WHERE id = ?", (organization_id, utcnow_iso(), role_id))
    return get_role(db, role_id)


def delete_role(db: Database, role_id: str) -> None:
    # Cleared explicitly (not just via the FK's ON DELETE SET NULL) so this
    # behaves identically on SQLite and MySQL. Affected users keep their
    # access level (users.role) — only the label goes away.
    db.execute_write("UPDATE users SET role_id = NULL WHERE role_id = ?", (role_id,))
    db.execute_write("DELETE FROM roles WHERE id = ?", (role_id,))


def managed_role_ids(db: Database, manager_id: str) -> set[str]:
    """Positions mapped to a bill code on a project this person manages."""
    rows = db.fetch_all(
        "SELECT DISTINCT pbc.role_id AS rid FROM project_bill_codes pbc JOIN projects p ON p.id = pbc.project_id "
        "WHERE p.manager_id = ? AND pbc.role_id IS NOT NULL", (manager_id,))
    return {r["rid"] for r in rows}

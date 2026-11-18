"""Raw, parameterized SQL for the `users` table. No ORM."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


def create_user(
    db: Database,
    *,
    email: str,
    full_name: str,
    role: str = "employee",
    hashed_password: Optional[str] = None,
    auth_provider: str = "local",
    manager_id: Optional[str] = None,
    organization_id: Optional[str] = None,
) -> dict:
    user_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO users (
            id, email, hashed_password, full_name, role, manager_id, organization_id, auth_provider, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, email, hashed_password, full_name, role, manager_id, organization_id, auth_provider, now, now),
    )
    return get_by_id(db, user_id)


def get_by_id(db: Database, user_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM users WHERE id = ?", (user_id,))


def get_by_email(db: Database, email: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM users WHERE email = ?", (email,))


def get_by_email_ci(db: Database, email: str) -> Optional[dict]:
    """Case-insensitive lookup — used when creating accounts so
    "Sales@x.com" and "sales@x.com" can't both exist, without changing how
    login matches existing emails."""
    return db.fetch_one("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email,))


def list_users(
    db: Database,
    *,
    role: Optional[str] = None,
    manager_id: Optional[str] = None,
    unassigned: bool = False,
    unassigned_project: bool = False,
    removed: bool = False,
) -> list[dict]:
    # Removed users are hidden everywhere (pickers, hierarchy…) and only listed when asked for.
    query = "SELECT * FROM users WHERE removed_at IS NOT NULL" if removed else "SELECT * FROM users WHERE removed_at IS NULL"
    params: list = []
    if role:
        query += " AND role = ?"
        params.append(role)
    if manager_id:
        query += " AND manager_id = ?"
        params.append(manager_id)
    if unassigned:
        query += " AND manager_id IS NULL"
    if unassigned_project:
        # Not currently a member of ANY project (regardless of that
        # project's status) — used by the Projects page's "Assign to"
        # picker so a manager searches only people who have nowhere to
        # log time yet, rather than every employee in the org.
        query += " AND NOT EXISTS (SELECT 1 FROM project_members pm WHERE pm.user_id = users.id)"
    query += " ORDER BY full_name ASC"
    return db.fetch_all(query, params)


def update_user(db: Database, user_id: str, fields: dict) -> Optional[dict]:
    if not fields:
        return get_by_id(db, user_id)
    fields = {**fields, "updated_at": utcnow_iso()}
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    params = list(fields.values()) + [user_id]
    db.execute_write(f"UPDATE users SET {set_clause} WHERE id = ?", params)
    return get_by_id(db, user_id)


def update_password(db: Database, user_id: str, hashed_password: str) -> None:
    db.execute_write(
        "UPDATE users SET hashed_password = ?, updated_at = ? WHERE id = ?",
        (hashed_password, utcnow_iso(), user_id),
    )

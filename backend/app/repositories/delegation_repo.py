"""Raw, parameterized SQL for `approval_delegations`."""
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_SELECT = """
    SELECT d.*, m.full_name AS manager_name,
           u.full_name AS delegate_name, u.email AS delegate_email
    FROM approval_delegations d
    JOIN users m ON m.id = d.manager_id
    LEFT JOIN users u ON u.id = d.delegate_id
"""


def get_by_id(db: Database, delegation_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE d.id = ?", (delegation_id,))


def create(db: Database, *, manager_id: str, mode: str, delegate_id: Optional[str], start: date, end: date,
           ai_rules: Optional[str] = None) -> dict:
    new_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO approval_delegations (id, manager_id, mode, delegate_id, start_date, end_date, ai_rules, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (new_id, manager_id, mode, delegate_id, start.isoformat(), end.isoformat(), ai_rules, now, now),
    )
    return get_by_id(db, new_id)


def list_given(db: Database, manager_id: str) -> list[dict]:
    return db.fetch_all(_SELECT + " WHERE d.manager_id = ? ORDER BY d.start_date DESC", (manager_id,))


def list_received(db: Database, delegate_id: str) -> list[dict]:
    return db.fetch_all(_SELECT + " WHERE d.delegate_id = ? ORDER BY d.start_date DESC", (delegate_id,))


def list_active(db: Database, today: date, *, manager_id: Optional[str] = None, delegate_id: Optional[str] = None,
                mode: Optional[str] = None) -> list[dict]:
    """Delegations that are in force on `today` (not revoked, inside their period)."""
    query = _SELECT + " WHERE d.revoked_at IS NULL AND d.start_date <= ? AND d.end_date >= ?"
    params: list = [today.isoformat(), today.isoformat()]
    if manager_id:
        query += " AND d.manager_id = ?"
        params.append(manager_id)
    if delegate_id:
        query += " AND d.delegate_id = ?"
        params.append(delegate_id)
    if mode:
        query += " AND d.mode = ?"
        params.append(mode)
    return db.fetch_all(query, params)


def has_overlap(db: Database, manager_id: str, mode: str, delegate_id: Optional[str], start: date, end: date) -> bool:
    query = """
        SELECT id FROM approval_delegations
        WHERE manager_id = ? AND mode = ? AND revoked_at IS NULL AND start_date <= ? AND end_date >= ?
    """
    params: list = [manager_id, mode, end.isoformat(), start.isoformat()]
    if delegate_id:
        query += " AND delegate_id = ?"
        params.append(delegate_id)
    return db.fetch_one(query, params) is not None


def revoke(db: Database, delegation_id: str) -> None:
    now = utcnow_iso()
    db.execute_write("UPDATE approval_delegations SET revoked_at = ?, updated_at = ? WHERE id = ?", (now, now, delegation_id))

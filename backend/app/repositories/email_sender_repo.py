"""Saved notification email senders. scope = 'global' or an organization id. Tables are created lazily."""
from typing import Optional

from app.core.security import utcnow_iso
from app.db.database import Database

_ready: set = set()


def ensure_tables(db: Database) -> None:
    key = (db.engine, id(db._conn)) if db.engine == "sqlite" else db.engine
    if key in _ready:
        return
    if db.engine == "mysql":
        db.execute("CREATE TABLE IF NOT EXISTS email_senders (scope VARCHAR(36) PRIMARY KEY, from_name VARCHAR(100) NOT NULL, from_email VARCHAR(254) NOT NULL, reply_to VARCHAR(254) NULL, updated_by VARCHAR(36) NULL, updated_at VARCHAR(40))")
    else:
        db.execute("CREATE TABLE IF NOT EXISTS email_senders (scope TEXT PRIMARY KEY, from_name TEXT NOT NULL, from_email TEXT NOT NULL, reply_to TEXT, updated_by TEXT, updated_at TEXT)")
    db.commit()
    _ready.add(key)


def get(db: Database, scope: str) -> Optional[dict]:
    ensure_tables(db)
    return db.fetch_one("SELECT scope, from_name, from_email, reply_to FROM email_senders WHERE scope = ?", (scope,))


def save(db: Database, scope: str, from_name: str, from_email: str, reply_to: Optional[str], user_id: Optional[str]) -> None:
    ensure_tables(db)
    now = utcnow_iso()
    if get(db, scope):
        db.execute_write("UPDATE email_senders SET from_name = ?, from_email = ?, reply_to = ?, updated_by = ?, updated_at = ? WHERE scope = ?", (from_name, from_email, reply_to, user_id, now, scope))
    else:
        db.execute_write("INSERT INTO email_senders (scope, from_name, from_email, reply_to, updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?)", (scope, from_name, from_email, reply_to, user_id, now))


def delete(db: Database, scope: str) -> None:
    ensure_tables(db)
    db.execute_write("DELETE FROM email_senders WHERE scope = ?", (scope,))

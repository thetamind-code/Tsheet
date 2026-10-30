"""
Migration: allow "admin" as the access level (`roles.base_role`) of a custom role.

The original `roles` table limited base_role to employee/manager. That has to be
widened so a superuser can create a role carrying Admin access (and so the
Assign Role page can promote an Employee to Admin).

schema_*.sql only run against a brand-new database, so an existing deployment
needs this run once. Safe to run more than once — it does nothing when the
table already accepts 'admin'.

Usage:
    python -m scripts.migrate_role_admin_access
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE_REBUILD = """
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TABLE roles_new (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    description         TEXT,
    base_role           TEXT NOT NULL CHECK (base_role IN ('employee', 'manager', 'admin')) DEFAULT 'employee',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
INSERT INTO roles_new (id, name, description, base_role, created_at, updated_at)
    SELECT id, name, description, base_role, created_at, updated_at FROM roles;
DROP TABLE roles;
ALTER TABLE roles_new RENAME TO roles;
COMMIT;
PRAGMA foreign_keys = ON;
"""


def widen_sqlite(db):
    row = db.fetch_one("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'roles'")
    if not row:
        print("`roles` table doesn't exist yet — run scripts.migrate_roles first (it already includes 'admin').")
        return
    if "'admin'" in row["sql"]:
        print("`roles.base_role` already accepts 'admin' — nothing to do.")
        return
    print("Widening `roles.base_role` to include 'admin' (rebuilding the table, data is kept)...")
    db.executescript(SQLITE_REBUILD)
    print("Done.")


def widen_mysql(db):
    row = db.fetch_one(
        """
        SELECT column_type AS ct FROM information_schema.columns
        WHERE table_schema = DATABASE() AND table_name = 'roles' AND column_name = 'base_role'
        """
    )
    if not row:
        print("`roles` table doesn't exist yet — run scripts.migrate_roles first (it already includes 'admin').")
        return
    if "'admin'" in str(row.get("ct") or row.get("CT") or row.get("column_type")):
        print("`roles.base_role` already accepts 'admin' — nothing to do.")
        return
    print("Widening `roles.base_role` to include 'admin'...")
    db.execute_write("ALTER TABLE roles MODIFY base_role ENUM('employee', 'manager', 'admin') NOT NULL DEFAULT 'employee'")
    db.commit()
    print("Done.")


def main():
    print(f"Role admin-access migration for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            widen_sqlite(db)
        else:
            widen_mysql(db)


if __name__ == "__main__":
    main()

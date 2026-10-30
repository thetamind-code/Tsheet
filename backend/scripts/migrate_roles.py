"""
Migration for custom roles (`roles` table + `users.role_id` column).

schema_sqlite.sql / schema_mysql.sql only run against a brand-new, empty
database, so an already-running deployment needs these backfilled
explicitly. Safe to run more than once.

Usage:
    python -m scripts.migrate_roles
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

CREATE_ROLES_SQLITE = """
CREATE TABLE IF NOT EXISTS roles (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    description         TEXT,
    base_role           TEXT NOT NULL CHECK (base_role IN ('employee', 'manager', 'admin')) DEFAULT 'employee',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
"""

CREATE_ROLES_MYSQL = """
CREATE TABLE IF NOT EXISTS roles (
    id                  CHAR(36)     NOT NULL,
    name                VARCHAR(100) NOT NULL,
    description         VARCHAR(500) NULL,
    base_role           ENUM('employee', 'manager', 'admin') NOT NULL DEFAULT 'employee',
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_roles_name (name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def ensure_roles_table(db):
    if db.engine == "sqlite":
        db.executescript(CREATE_ROLES_SQLITE)
    else:
        db.execute_write(CREATE_ROLES_MYSQL)
        db.commit()


def ensure_role_id_column(db):
    """CREATE TABLE IF NOT EXISTS never adds a column to a `users` table that
    already existed — same story as migrate_licensing.py's ensure_* helpers."""
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(users)")
        if any(c["name"] == "role_id" for c in cols):
            print("`users.role_id` already present — nothing to add.")
            return
        print("`users.role_id` missing — adding it now.")
        db.execute_write("ALTER TABLE users ADD COLUMN role_id TEXT REFERENCES roles(id) ON DELETE SET NULL")
        db.commit()
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'users' AND column_name = 'role_id'
            """
        )
        if row and int(row["n"]) > 0:
            print("`users.role_id` already present — nothing to add.")
            return
        print("`users.role_id` missing — adding it now.")
        db.execute_write("ALTER TABLE users ADD COLUMN role_id CHAR(36) NULL")
        db.execute_write("ALTER TABLE users ADD KEY idx_users_role_id (role_id)")
        db.execute_write(
            "ALTER TABLE users ADD CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES roles (id) "
            "ON DELETE SET NULL ON UPDATE CASCADE"
        )
        db.commit()


def main():
    print(f"Setting up custom roles for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_roles_table(db)
        print("`roles` table ready.")
        ensure_role_id_column(db)
    print("Done.")


if __name__ == "__main__":
    main()

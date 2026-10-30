"""
Migration: adds `users.organization_id` — the one organization an Admin is tied
to (set by the superuser on the User & Role Setup page). An Admin can add/edit
the details of that organization only.

Run `migrate_organizations` first (it creates the `organizations` table).
schema_*.sql only run against a brand-new database, so an existing deployment
needs this once. Safe to run more than once.

Usage:
    python -m scripts.migrate_user_organization
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def ensure_column(db):
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(users)")
        if any(c["name"] == "organization_id" for c in cols):
            print("`users.organization_id` already present — nothing to add.")
            return
        print("`users.organization_id` missing — adding it now.")
        db.execute_write("ALTER TABLE users ADD COLUMN organization_id TEXT REFERENCES organizations(id) ON DELETE SET NULL")
        db.commit()
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'users' AND column_name = 'organization_id'
            """
        )
        if row and int(row["n"]) > 0:
            print("`users.organization_id` already present — nothing to add.")
            return
        print("`users.organization_id` missing — adding it now.")
        db.execute_write("ALTER TABLE users ADD COLUMN organization_id CHAR(36) NULL")
        db.execute_write("ALTER TABLE users ADD KEY idx_users_organization_id (organization_id)")
        db.execute_write(
            "ALTER TABLE users ADD CONSTRAINT fk_users_organization FOREIGN KEY (organization_id) "
            "REFERENCES organizations (id) ON DELETE SET NULL ON UPDATE CASCADE"
        )
        db.commit()


def main():
    print(f"Admin → organization link for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_column(db)
    print("Done.")


if __name__ == "__main__":
    main()

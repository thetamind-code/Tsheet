"""
Migration: adds the user removal / archive columns to `users`:
removed_at, removed_by (removed from the organization), archived_at, archived_by, purge_status
(archived users are marked 'pending' for the data-purging job). Safe to run more than once.

Usage:
    python -m scripts.migrate_user_removal
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

COLUMNS = {  # name: (sqlite type, mysql type)
    "removed_at": ("TEXT", "DATETIME(6) NULL"),
    "removed_by": ("TEXT", "CHAR(36) NULL"),
    "archived_at": ("TEXT", "DATETIME(6) NULL"),
    "archived_by": ("TEXT", "CHAR(36) NULL"),
    "purge_status": ("TEXT", "VARCHAR(20) NULL"),
}


def main():
    print(f"users removal columns for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        for name, (lite, my) in COLUMNS.items():
            if db.engine == "sqlite":
                have = any(r["name"] == name for r in db.fetch_all("PRAGMA table_info(users)"))
                ddl = f"ALTER TABLE users ADD COLUMN {name} {lite}"
            else:
                have = bool(db.fetch_one(
                    "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
                    "AND table_name = 'users' AND column_name = ?", (name,)))
                ddl = f"ALTER TABLE users ADD COLUMN {name} {my}"
            if not have:
                db.execute_write(ddl)
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

"""
Migration: adds `bill_codes.created_by` and `roles.created_by` (who created the bill code / position). Managers see only the bill codes and positions they created.
Existing codes get NULL (visible to admins of their organization, not to managers except through their own projects).
Safe to re-run.

Usage:
    python -m scripts.migrate_bill_code_owner
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def _has_column(db, table: str) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == "created_by" for c in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = ? AND column_name = 'created_by'", (table,)))


def main():
    print(f"created_by on bill_codes and roles for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        for table in ("bill_codes", "roles"):
            if _has_column(db, table):
                print(f"  {table}: column already there")
            elif db.engine == "sqlite":
                db.execute_write(f"ALTER TABLE {table} ADD COLUMN created_by TEXT")
                print(f"  {table}: added created_by")
            else:
                db.execute_write(f"ALTER TABLE {table} ADD COLUMN created_by CHAR(36) NULL AFTER organization_id")
                print(f"  {table}: added created_by")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

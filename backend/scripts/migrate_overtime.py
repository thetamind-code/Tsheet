"""
Migration: overtime support.
  * project_bill_codes.overtime_bill_code_id: the bill code (of the same project) that overtime hours worked
    under a bill code are logged and billed on;
  * timesheet_entries.is_overtime: 1 for hours logged on that overtime code.
Safe to re-run.

Usage:
    python -m scripts.migrate_overtime
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

# table, column, sqlite DDL, mysql DDL
COLUMNS = [
    ("project_bill_codes", "overtime_bill_code_id", "TEXT", "CHAR(36) NULL"),
    ("timesheet_entries", "is_overtime", "INTEGER NOT NULL DEFAULT 0", "TINYINT(1) NOT NULL DEFAULT 0"),
]


def _has_column(db, table: str, column: str) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == column for c in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?",
        (table, column)))


def main():
    print(f"overtime columns for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        for table, column, lite, my in COLUMNS:
            if _has_column(db, table, column):
                print(f"  {table}.{column} already there")
                continue
            db.execute_write(f"ALTER TABLE {table} ADD COLUMN {column} {lite if db.engine == 'sqlite' else my}")
            print(f"  added {table}.{column}")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

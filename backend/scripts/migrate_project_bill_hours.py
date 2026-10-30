"""
Migration: adds `projects.bill_hours` - the billable hours per day for a project
(for example 8 or 9). Existing projects get 8. schema_*.sql only run against a
brand-new database, so an existing deployment needs this once. Safe to re-run.

Usage:
    python -m scripts.migrate_project_bill_hours
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def ensure_column(db):
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(projects)")
        if any(c["name"] == "bill_hours" for c in cols):
            print("`projects.bill_hours` already present - nothing to add.")
            return
        print("`projects.bill_hours` missing - adding it now.")
        db.execute_write("ALTER TABLE projects ADD COLUMN bill_hours REAL NOT NULL DEFAULT 8")
        db.commit()
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'projects' AND column_name = 'bill_hours'
            """
        )
        if row and int(row["n"]) > 0:
            print("`projects.bill_hours` already present - nothing to add.")
            return
        print("`projects.bill_hours` missing - adding it now.")
        db.execute_write("ALTER TABLE projects ADD COLUMN bill_hours DECIMAL(5,2) NOT NULL DEFAULT 8.00")
        db.commit()


def main():
    print(f"Project bill hours for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_column(db)
    print("Done.")


if __name__ == "__main__":
    main()

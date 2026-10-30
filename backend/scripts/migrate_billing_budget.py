"""
Migration: adds `project_billing_settings.budgeted_cost` (the planned cost of
delivering a Fixed Price project, used for cost variance and profit/loss).
Run it after migrate_billing. schema_*.sql only run on a brand-new database,
so an existing deployment needs this once. Safe to re-run.

Usage:
    python -m scripts.migrate_billing_budget
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def column_exists(db) -> bool:
    if db.engine == "mysql":
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = ? AND table_name = 'project_billing_settings' AND column_name = 'budgeted_cost'
            """,
            (settings.MYSQL_DATABASE,),
        )
        return bool(row and row["n"])
    return any(r["name"] == "budgeted_cost" for r in db.fetch_all("PRAGMA table_info(project_billing_settings)"))


def main():
    print(f"Checking `project_billing_settings.budgeted_cost` for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if column_exists(db):
            print("Column already present - nothing to do.")
            return
        col = "DECIMAL(14,2) NULL" if db.engine == "mysql" else "REAL"
        db.execute_write(f"ALTER TABLE project_billing_settings ADD COLUMN budgeted_cost {col}")
        db.commit()
        print("Added `budgeted_cost`. Done.")


if __name__ == "__main__":
    main()

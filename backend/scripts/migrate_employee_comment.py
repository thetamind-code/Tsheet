"""
One-off migration for deployments whose `timesheets` table predates the
`employee_comment` column (the "Weekly Summary" field on the timesheet page).

`schema_mysql.sql` / `schema_sqlite.sql` already define this column, but that
file only runs against a brand-new, empty database — MySQL's docker
entrypoint only executes /docker-entrypoint-initdb.d scripts the first time
a fresh data volume is created, and `init_db.py` skips seeding (and never
re-applies schema changes) once users already exist. Any database created
before this column was added needs it backfilled explicitly. This script is
safe to run more than once: it checks for the column first and does nothing
if it's already there.

Usage:
    python -m scripts.migrate_employee_comment
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def column_exists_mysql(db) -> bool:
    # `db.execute` translates `?` placeholders to MySQL's `%s` style itself —
    # see app/db/database.py — so this is written with `?` like every other
    # query in the app, regardless of engine.
    row = db.fetch_one(
        """
        SELECT COUNT(*) AS n
        FROM information_schema.columns
        WHERE table_schema = ? AND table_name = 'timesheets' AND column_name = 'employee_comment'
        """,
        (settings.MYSQL_DATABASE,),
    )
    return bool(row and row["n"])


def column_exists_sqlite(db) -> bool:
    rows = db.fetch_all("PRAGMA table_info(timesheets)")
    return any(r["name"] == "employee_comment" for r in rows)


def main():
    print(f"Checking `timesheets.employee_comment` for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        exists = column_exists_mysql(db) if db.engine == "mysql" else column_exists_sqlite(db)
        if exists:
            print("Column already present — nothing to do.")
            return

        print("Column missing — adding it now.")
        db.execute_write("ALTER TABLE timesheets ADD COLUMN employee_comment TEXT NULL")
        print("Done. `employee_comment` is now backed by the database and will persist on save.")


if __name__ == "__main__":
    main()

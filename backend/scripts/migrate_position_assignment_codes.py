"""
Migration: adds `roles.position_code` (POS-0001 style) and `project_assignments.assignment_code` (ASN-0001 style),
both unique, and gives every existing position / assignment one, oldest first. Safe to re-run.

Usage:
    python -m scripts.migrate_position_assignment_codes
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection
from app.repositories import assignment_repo, role_repo

# table, column, mysql type, unique index name, next-code function
TARGETS = [
    ("roles", "position_code", "VARCHAR(40) NULL", "uq_roles_position_code", role_repo.next_position_code),
    ("project_assignments", "assignment_code", "VARCHAR(40) NULL", "uq_project_assignments_code", assignment_repo.next_assignment_code),
]


def _has_column(db, table: str, column: str) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == column for c in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?",
        (table, column)))


def main():
    print(f"position / assignment codes for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        for table, column, my_type, index, next_code in TARGETS:
            if not _has_column(db, table, column):
                db.execute_write(f"ALTER TABLE {table} ADD COLUMN {column} {'TEXT' if db.engine == 'sqlite' else my_type}")
                print(f"  added {table}.{column}")
            todo = db.fetch_all(f"SELECT id FROM {table} WHERE {column} IS NULL OR {column} = '' ORDER BY created_at, id")
            for r in todo:
                db.execute_write(f"UPDATE {table} SET {column} = ? WHERE id = ?", (next_code(db), r["id"]))
            if db.engine == "sqlite":
                db.execute_write(f"CREATE UNIQUE INDEX IF NOT EXISTS {index} ON {table}({column})")
            elif not db.fetch_one(
                "SELECT 1 AS x FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = ? AND index_name = ?",
                (table, index)):
                db.execute_write(f"ALTER TABLE {table} ADD UNIQUE KEY {index} ({column})")
            print(f"  gave {len(todo)} existing row(s) in {table} a code")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

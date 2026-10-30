"""
Migration: leave approvals. Adds status / reviewed_by / reviewed_at / review_note to `leaves`.
Leaves that already exist are marked 'approved' (they were accepted before approvals existed).
Run after migrate_leaves. Safe to run more than once.

Usage:
    python -m scripts.migrate_leave_approvals
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def _has_column(db, table, column):
    if db.engine == "sqlite":
        return any(r["name"] == column for r in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?",
        (table, column)))


def main():
    print(f"Leave approvals for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        fresh = not _has_column(db, "leaves", "status")
        if db.engine == "sqlite":
            cols = {
                "status": "TEXT NOT NULL DEFAULT 'pending'",
                "reviewed_by": "TEXT REFERENCES users(id) ON DELETE SET NULL",
                "reviewed_at": "TEXT",
                "review_note": "TEXT",
            }
        else:
            cols = {
                "status": "ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending'",
                "reviewed_by": "CHAR(36) NULL",
                "reviewed_at": "DATETIME(6) NULL",
                "review_note": "VARCHAR(255) NULL",
            }
        for name, ddl in cols.items():
            if not _has_column(db, "leaves", name):
                db.execute_write(f"ALTER TABLE leaves ADD COLUMN {name} {ddl}")
        if fresh:
            db.execute_write("UPDATE leaves SET status = 'approved'")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

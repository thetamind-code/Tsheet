"""
Migration: adds `users.is_active` (1 = can sign in, 0 = disabled). Everyone already in the system stays enabled.
Safe to run more than once.

Usage:
    python -m scripts.migrate_user_active
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def main():
    print(f"users.is_active for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            have = any(r["name"] == "is_active" for r in db.fetch_all("PRAGMA table_info(users)"))
            ddl = "ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1"
        else:
            have = bool(db.fetch_one(
                "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
                "AND table_name = 'users' AND column_name = 'is_active'"))
            ddl = "ALTER TABLE users ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1"
        if not have:
            db.execute_write(ddl)
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

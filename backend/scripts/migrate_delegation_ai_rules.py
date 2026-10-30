"""
Migration: adds `approval_delegations.ai_rules` (TEXT, JSON) so each AI-agent
delegation can carry its own approval rules (max hours per day / week, etc.).
Existing delegations keep working: an empty value means the default rules.
schema_*.sql only run on a brand-new database, so an existing deployment needs
this once. Safe to re-run.

Usage:
    python -m scripts.migrate_delegation_ai_rules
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
            WHERE table_schema = ? AND table_name = 'approval_delegations' AND column_name = 'ai_rules'
            """,
            (settings.MYSQL_DATABASE,),
        )
        return bool(row and row["n"])
    return any(r["name"] == "ai_rules" for r in db.fetch_all("PRAGMA table_info(approval_delegations)"))


def main():
    print(f"Checking `approval_delegations.ai_rules` for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if column_exists(db):
            print("Column already present - nothing to do.")
            return
        db.execute_write("ALTER TABLE approval_delegations ADD COLUMN ai_rules TEXT NULL")
        db.commit()
        print("Added `ai_rules`. Done.")


if __name__ == "__main__":
    main()

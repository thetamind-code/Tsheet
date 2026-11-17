"""
Migration: organization code (its projects' codes are PRJ-<code>-0001, e.g. PRJ-ABC-0001).
  * organizations.code - added, and filled for every existing organization from its name
    (initials of a multi-word name, first letters of a single word; made unique with a number).
Existing project codes are not changed; new projects get PRJ-<organization code>-0001 style codes.
Safe to re-run.

Usage:
    python -m scripts.migrate_org_code
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection
from app.services.organization_service import derive_code, unique_code


def _has_column(db, table: str, column: str) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == column for c in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?",
        (table, column)))


def main():
    print(f"organization code for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if not _has_column(db, "organizations", "code"):
            db.execute_write("ALTER TABLE organizations ADD COLUMN code " + ("TEXT" if db.engine == "sqlite" else "VARCHAR(12) NULL"))
            print("  added organizations.code")
        filled = 0
        for o in db.fetch_all("SELECT id, name FROM organizations WHERE code IS NULL OR code = '' ORDER BY created_at"):
            code = unique_code(db, derive_code(o["name"]), exclude_id=o["id"])
            db.execute_write("UPDATE organizations SET code = ? WHERE id = ?", (code, o["id"]))
            print(f"  {o['name']} -> {code}")
            filled += 1
        db.commit()
    print(f"Done ({filled} organization(s) given a code).")


if __name__ == "__main__":
    main()

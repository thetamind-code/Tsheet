"""
Migration: licenses become per organization, with a start date and a manual on/off switch.
Adds to `license_activation_codes`:
  organization_id   the organization the license belongs to (existing codes: the only organization if there is
                    exactly one, otherwise empty; assign the rest from the Activation page)
  starts_at         first day the license is valid (existing codes: the day they were registered)
  is_enabled        1 = on, 0 = manually expired by the superuser (existing codes stay on)
Safe to run more than once.

Usage:
    python -m scripts.migrate_license_orgs
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def _has(db, column: str) -> bool:
    if db.engine == "sqlite":
        return any(r["name"] == column for r in db.fetch_all("PRAGMA table_info(license_activation_codes)"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = 'license_activation_codes' AND column_name = ?", (column,)))


def main():
    print(f"license_activation_codes (organization, start date, on/off) for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        sqlite = db.engine == "sqlite"
        if not _has(db, "organization_id"):
            if sqlite:
                db.execute_write("ALTER TABLE license_activation_codes ADD COLUMN organization_id TEXT REFERENCES organizations(id) ON DELETE SET NULL")
                db.execute_write("CREATE INDEX IF NOT EXISTS idx_license_activation_codes_org ON license_activation_codes(organization_id)")
            else:
                db.execute_write("ALTER TABLE license_activation_codes ADD COLUMN organization_id CHAR(36) NULL, "
                                 "ADD KEY idx_license_activation_codes_org (organization_id), "
                                 "ADD CONSTRAINT fk_license_activation_codes_org FOREIGN KEY (organization_id) "
                                 "REFERENCES organizations (id) ON DELETE SET NULL ON UPDATE CASCADE")
            print("  added organization_id")
        if not _has(db, "starts_at"):
            db.execute_write("ALTER TABLE license_activation_codes ADD COLUMN starts_at " + ("TEXT" if sqlite else "DATE NULL"))
            print("  added starts_at")
        if not _has(db, "is_enabled"):
            db.execute_write("ALTER TABLE license_activation_codes ADD COLUMN is_enabled "
                             + ("INTEGER NOT NULL DEFAULT 1" if sqlite else "TINYINT(1) NOT NULL DEFAULT 1"))
            print("  added is_enabled")
        db.execute_write("UPDATE license_activation_codes SET starts_at = " + ("substr(created_at, 1, 10)" if sqlite else "DATE(created_at)")
                         + " WHERE starts_at IS NULL")
        orgs = db.fetch_all("SELECT id FROM organizations")
        if len(orgs) == 1:
            n = db.execute_write("UPDATE license_activation_codes SET organization_id = ? WHERE organization_id IS NULL", (orgs[0]["id"],))
            if n:
                print(f"  assigned {n} existing license(s) to the only organization")
        left = db.fetch_one("SELECT COUNT(*) AS n FROM license_activation_codes WHERE organization_id IS NULL")
        if left and int(left["n"]):
            print(f"  {left['n']} license(s) have no organization yet: assign them on the Activation page.")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

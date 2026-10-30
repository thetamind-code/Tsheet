"""
Migration: adds `bill_codes.bill_type` - "billable" or "non_billable". Hours
logged under a non-billable bill code are not chargeable. Existing bill codes
become "billable". schema_*.sql only run against a brand-new database, so an
existing deployment needs this once. Safe to re-run.

Run `migrate_bill_codes` first (it creates the `bill_codes` table).

Usage:
    python -m scripts.migrate_bill_code_type
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def ensure_column(db):
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(bill_codes)")
        if any(c["name"] == "bill_type" for c in cols):
            print("`bill_codes.bill_type` already present - nothing to add.")
            return
        print("`bill_codes.bill_type` missing - adding it now.")
        db.execute_write(
            "ALTER TABLE bill_codes ADD COLUMN bill_type TEXT NOT NULL DEFAULT 'billable' "
            "CHECK (bill_type IN ('billable', 'non_billable'))"
        )
        db.commit()
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'bill_codes' AND column_name = 'bill_type'
            """
        )
        if row and int(row["n"]) > 0:
            print("`bill_codes.bill_type` already present - nothing to add.")
            return
        print("`bill_codes.bill_type` missing - adding it now.")
        db.execute_write(
            "ALTER TABLE bill_codes ADD COLUMN bill_type ENUM('billable', 'non_billable') NOT NULL DEFAULT 'billable'"
        )
        db.commit()


def main():
    print(f"Bill code type for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_column(db)
    print("Done.")


if __name__ == "__main__":
    main()

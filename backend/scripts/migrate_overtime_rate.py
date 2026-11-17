"""
Migration: overtime as a percentage of the bill code's rate (replaces the separate overtime bill code).
  * project_bill_codes.overtime_enabled  - overtime on/off for the line;
  * project_bill_codes.overtime_percent  - overtime rate as a % of the line's bill rate (150 = 1.5x).
Lines that already had an overtime bill code are converted (enabled, percent = overtime rate / base rate).
Run after migrate_overtime. Safe to re-run.

Usage:
    python -m scripts.migrate_overtime_rate
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

COLUMNS = [
    ("project_bill_codes", "overtime_enabled", "INTEGER NOT NULL DEFAULT 0", "TINYINT(1) NOT NULL DEFAULT 0"),
    ("project_bill_codes", "overtime_percent", "REAL", "DECIMAL(7,2) NULL"),
    ("timesheet_entries", "is_overtime", "INTEGER NOT NULL DEFAULT 0", "TINYINT(1) NOT NULL DEFAULT 0"),
]


def _has_column(db, table: str, column: str) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == column for c in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?",
        (table, column)))


def main():
    print(f"overtime rate columns for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        added = False
        for table, column, lite, my in COLUMNS:
            if _has_column(db, table, column):
                print(f"  {table}.{column} already there")
                continue
            db.execute_write(f"ALTER TABLE {table} ADD COLUMN {column} {lite if db.engine == 'sqlite' else my}")
            print(f"  added {table}.{column}")
            added = added or column == "overtime_enabled"
        # carry over lines that used a separate overtime bill code
        if added and _has_column(db, "project_bill_codes", "overtime_bill_code_id"):
            rows = db.fetch_all(
                "SELECT pb.id, pb.bill_rate, o.bill_rate AS ot_rate FROM project_bill_codes pb "
                "JOIN project_bill_codes o ON o.project_id = pb.project_id AND o.bill_code_id = pb.overtime_bill_code_id "
                "WHERE pb.overtime_bill_code_id IS NOT NULL")
            for r in rows:
                base = float(r["bill_rate"] or 0)
                pct = round(float(r["ot_rate"]) / base * 100, 2) if base > 0 else 150
                db.execute_write("UPDATE project_bill_codes SET overtime_enabled = 1, overtime_percent = ? WHERE id = ?", (pct, r["id"]))
            print(f"  converted {len(rows)} line(s) from an overtime bill code to a percentage")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

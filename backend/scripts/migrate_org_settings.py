"""
Migration: per-organization settings (country for holidays, default currency) and per-organization holidays.
Creates `organization_settings`; makes `holidays` per organization. If the earlier global `holidays` table
(country_code, no organization) exists, its country and days are copied to every organization, then it is
replaced. Safe to run more than once; also fine on a database that never had the global holidays table.

Usage:
    python -m scripts.migrate_org_settings
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.core.security import new_uuid, utcnow_iso
from app.db.database import get_connection

SQLITE = (
    "CREATE TABLE IF NOT EXISTS organization_settings (organization_id TEXT PRIMARY KEY REFERENCES organizations(id) "
    "ON DELETE CASCADE, country_code TEXT, currency TEXT, updated_at TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS holidays (
        id TEXT PRIMARY KEY, organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        holiday_date TEXT NOT NULL, name TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (organization_id, holiday_date))""",
    "CREATE INDEX IF NOT EXISTS idx_holidays_org_date ON holidays(organization_id, holiday_date)",
)
MYSQL = (
    """CREATE TABLE IF NOT EXISTS organization_settings (
        organization_id CHAR(36) NOT NULL, country_code VARCHAR(8) NULL, currency VARCHAR(8) NULL,
        updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY (organization_id),
        CONSTRAINT fk_org_settings_org FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE ON UPDATE CASCADE)
        ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS holidays (
        id CHAR(36) NOT NULL, organization_id CHAR(36) NOT NULL, holiday_date DATE NOT NULL, name VARCHAR(150) NOT NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY (id),
        UNIQUE KEY uq_holidays_org_date (organization_id, holiday_date),
        CONSTRAINT fk_holidays_org FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE ON UPDATE CASCADE)
        ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
)


def _has_column(db, table, column):
    if db.engine == "sqlite":
        return any(r["name"] == column for r in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?",
        (table, column)))


def _has_table(db, table):
    if db.engine == "sqlite":
        return bool(db.fetch_one("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = ?", (table,)))


def main():
    print(f"Organization settings for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        old_rows, old_country = [], None
        if _has_table(db, "holidays") and not _has_column(db, "holidays", "organization_id"):
            old_rows = db.fetch_all("SELECT holiday_date, name FROM holidays")
            if _has_table(db, "app_settings"):
                k = "key" if db.engine == "sqlite" else "`key`"
                row = db.fetch_one(f"SELECT value FROM app_settings WHERE {k} = 'holiday_country'")
                old_country = (row or {}).get("value")
            db.execute_write("DROP TABLE holidays")
        for stmt in (SQLITE if db.engine == "sqlite" else MYSQL):
            db.execute_write(stmt)
        if old_rows or old_country:
            now = utcnow_iso()
            for o in db.fetch_all("SELECT id FROM organizations"):
                if old_country and not db.fetch_one("SELECT 1 AS x FROM organization_settings WHERE organization_id = ?", (o["id"],)):
                    db.execute_write("INSERT INTO organization_settings (organization_id, country_code, updated_at) VALUES (?, ?, ?)",
                                     (o["id"], old_country, now))
                for r in old_rows:
                    db.execute_write("INSERT INTO holidays (id, organization_id, holiday_date, name, created_at) VALUES (?, ?, ?, ?, ?)",
                                     (new_uuid(), o["id"], str(r["holiday_date"])[:10], r["name"], now))
            print(f"Copied the global country and {len(old_rows)} holidays to each organization.")
        if _has_table(db, "app_settings"):
            db.execute_write("DROP TABLE app_settings")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

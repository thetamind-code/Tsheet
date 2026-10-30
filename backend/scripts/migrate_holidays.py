"""
Migration: National holidays for the Leave Calendars. Creates `app_settings` and `holidays`.
Safe to run more than once.

Usage:
    python -m scripts.migrate_holidays
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = (
    "CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT, updated_at TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS holidays (
        id TEXT PRIMARY KEY, country_code TEXT NOT NULL, holiday_date TEXT NOT NULL, name TEXT NOT NULL,
        created_at TEXT NOT NULL, UNIQUE (country_code, holiday_date))""",
    "CREATE INDEX IF NOT EXISTS idx_holidays_country_date ON holidays(country_code, holiday_date)",
)
MYSQL = (
    """CREATE TABLE IF NOT EXISTS app_settings (
        `key` VARCHAR(64) NOT NULL, value VARCHAR(255) NULL, updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        PRIMARY KEY (`key`)) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS holidays (
        id CHAR(36) NOT NULL, country_code VARCHAR(8) NOT NULL, holiday_date DATE NOT NULL, name VARCHAR(150) NOT NULL,
        created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY (id),
        UNIQUE KEY uq_holidays_country_date (country_code, holiday_date))
        ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
)


def main():
    print(f"Holidays tables for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        for stmt in (SQLITE if db.engine == "sqlite" else MYSQL):
            db.execute_write(stmt)
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

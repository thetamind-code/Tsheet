"""
Migration for the bill_codes master-data table. schema_*.sql only run on a
brand-new database, so an already-running deployment needs this once. Safe to
re-run.

Usage:
    python -m scripts.migrate_bill_codes
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

CREATE_SQLITE = """
CREATE TABLE IF NOT EXISTS bill_codes (
    id                  TEXT PRIMARY KEY,
    code                TEXT NOT NULL UNIQUE,
    description         TEXT,
    is_active           INTEGER NOT NULL DEFAULT 1,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
"""

CREATE_MYSQL = """
CREATE TABLE IF NOT EXISTS bill_codes (
    id                  CHAR(36)     NOT NULL,
    code                VARCHAR(50)  NOT NULL,
    description         VARCHAR(500) NULL,
    is_active           TINYINT(1)   NOT NULL DEFAULT 1,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_bill_codes_code (code)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def main():
    print(f"Setting up bill_codes for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(CREATE_SQLITE)
        else:
            db.execute_write(CREATE_MYSQL)
            db.commit()
    print("`bill_codes` table ready. Done.")


if __name__ == "__main__":
    main()

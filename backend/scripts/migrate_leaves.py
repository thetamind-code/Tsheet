"""
Migration: creates the `leaves` table for the Leave Calendar (one row per leave an employee marks or imports).
schema_*.sql only run against a brand-new database, so an existing deployment needs this once.
Safe to run more than once.

Usage:
    python -m scripts.migrate_leaves
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = """
CREATE TABLE IF NOT EXISTS leaves (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    leave_type          TEXT NOT NULL CHECK (leave_type IN ('annual', 'sick', 'casual', 'comp', 'unpaid')),
    from_date           TEXT NOT NULL,
    to_date             TEXT NOT NULL CHECK (to_date >= from_date),
    day_part            TEXT NOT NULL DEFAULT 'full' CHECK (day_part IN ('full', 'first', 'second')),
    days                REAL NOT NULL,
    reason              TEXT,
    source              TEXT NOT NULL DEFAULT 'manual',
    created_at          TEXT NOT NULL
)
"""
SQLITE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_leaves_user_dates ON leaves(user_id, from_date, to_date)",
    "CREATE INDEX IF NOT EXISTS idx_leaves_org_dates ON leaves(organization_id, from_date)",
)
MYSQL = """
CREATE TABLE IF NOT EXISTS leaves (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    organization_id     CHAR(36)     NULL,
    leave_type          ENUM('annual', 'sick', 'casual', 'comp', 'unpaid') NOT NULL,
    from_date           DATE         NOT NULL,
    to_date             DATE         NOT NULL,
    day_part            ENUM('full', 'first', 'second') NOT NULL DEFAULT 'full',
    days                DECIMAL(4,1) NOT NULL,
    reason              VARCHAR(120) NULL,
    source              VARCHAR(10)  NOT NULL DEFAULT 'manual',
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_leaves_user_dates (user_id, from_date, to_date),
    KEY idx_leaves_org_dates (organization_id, from_date),
    CONSTRAINT fk_leaves_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_leaves_organization FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def main():
    print(f"Leave calendar table for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.execute_write(SQLITE)
            for stmt in SQLITE_INDEXES:
                db.execute_write(stmt)
        else:
            db.execute_write(MYSQL)
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

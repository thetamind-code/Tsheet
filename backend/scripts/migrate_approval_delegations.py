"""
Migration: creates the `approval_delegations` table (a manager hands timesheet
approvals to a named person, or to the AI agent, for a period of time).
schema_*.sql only run on a brand-new database, so an existing deployment needs
this once. Safe to re-run.

Usage:
    python -m scripts.migrate_approval_delegations
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

CREATE_SQLITE = """
-- Approval delegation: a manager hands approvals to a person, or to the AI agent, for a period.
CREATE TABLE IF NOT EXISTS approval_delegations (
    id                  TEXT PRIMARY KEY,
    manager_id          TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mode                TEXT NOT NULL,
    delegate_id         TEXT REFERENCES users(id) ON DELETE CASCADE,
    start_date          TEXT NOT NULL,
    end_date            TEXT NOT NULL,
    revoked_at          TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approval_delegations_manager_id ON approval_delegations(manager_id);
CREATE INDEX IF NOT EXISTS idx_approval_delegations_delegate_id ON approval_delegations(delegate_id);
"""

CREATE_MYSQL = """
CREATE TABLE IF NOT EXISTS approval_delegations (
    id                  CHAR(36)     NOT NULL,
    manager_id          CHAR(36)     NOT NULL,
    mode                VARCHAR(10)  NOT NULL,
    delegate_id         CHAR(36)     NULL,
    start_date          DATE         NOT NULL,
    end_date            DATE         NOT NULL,
    revoked_at          DATETIME(6)  NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_approval_delegations_manager_id (manager_id),
    KEY idx_approval_delegations_delegate_id (delegate_id),
    CONSTRAINT fk_approval_delegations_manager FOREIGN KEY (manager_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_approval_delegations_delegate FOREIGN KEY (delegate_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT chk_delegation_dates CHECK (start_date <= end_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def main():
    print(f"Setting up approval delegations for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(CREATE_SQLITE)
        else:
            db.execute_write(CREATE_MYSQL)
            db.commit()
    print("`approval_delegations` table ready. Done.")


if __name__ == "__main__":
    main()

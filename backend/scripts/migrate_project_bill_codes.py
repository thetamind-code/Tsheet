"""
Migration for project_bill_codes (bill codes attached to projects with
per-project rates). Requires migrate_bill_codes.py to have run first (this
table references bill_codes). Safe to re-run.

Usage:
    python -m scripts.migrate_project_bill_codes
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

CREATE_SQLITE = """
CREATE TABLE IF NOT EXISTS project_bill_codes (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    bill_code_id        TEXT NOT NULL UNIQUE REFERENCES bill_codes(id) ON DELETE RESTRICT,
    bill_rate           REAL NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_bill_codes_project_id ON project_bill_codes(project_id);
"""

CREATE_MYSQL = """
CREATE TABLE IF NOT EXISTS project_bill_codes (
    id                  CHAR(36)      NOT NULL,
    project_id          CHAR(36)      NOT NULL,
    bill_code_id        CHAR(36)      NOT NULL,
    bill_rate           DECIMAL(12,2) NOT NULL DEFAULT 0,
    created_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_project_bill_codes_bill_code (bill_code_id),
    KEY idx_project_bill_codes_project_id (project_id),
    CONSTRAINT fk_project_bill_codes_project
        FOREIGN KEY (project_id) REFERENCES projects (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_bill_codes_bill_code
        FOREIGN KEY (bill_code_id) REFERENCES bill_codes (id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def main():
    print(f"Setting up project_bill_codes for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(CREATE_SQLITE)
        else:
            db.execute_write(CREATE_MYSQL)
            db.commit()
    print("`project_bill_codes` table ready. Done.")


if __name__ == "__main__":
    main()

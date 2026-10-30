"""
Migration for project assignments:
  * adds `project_bill_codes.role_id` (the project role a bill code is mapped
    to on a project) plus its (project, role) uniqueness, and
  * creates the `project_assignments` table.

Run AFTER migrate_roles.py, migrate_bill_codes.py and
migrate_project_bill_codes.py (it references those tables). Safe to re-run.

Usage:
    python -m scripts.migrate_project_assignments
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

CREATE_SQLITE = """
CREATE TABLE IF NOT EXISTS project_assignments (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id             TEXT NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    bill_code_id        TEXT NOT NULL REFERENCES bill_codes(id) ON DELETE RESTRICT,
    bill_rate           REAL NOT NULL DEFAULT 0,
    start_date          TEXT NOT NULL,
    end_date            TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_assignments_project_id ON project_assignments(project_id);
CREATE INDEX IF NOT EXISTS idx_project_assignments_user_id ON project_assignments(user_id);
"""

CREATE_MYSQL = """
CREATE TABLE IF NOT EXISTS project_assignments (
    id                  CHAR(36)      NOT NULL,
    project_id          CHAR(36)      NOT NULL,
    user_id             CHAR(36)      NOT NULL,
    role_id             CHAR(36)      NOT NULL,
    bill_code_id        CHAR(36)      NOT NULL,
    bill_rate           DECIMAL(12,2) NOT NULL DEFAULT 0,
    start_date          DATE          NOT NULL,
    end_date            DATE          NOT NULL,
    created_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_project_assignments_project_id (project_id),
    KEY idx_project_assignments_user_id (user_id),
    CONSTRAINT fk_project_assignments_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_assignments_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_assignments_role FOREIGN KEY (role_id) REFERENCES roles (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_project_assignments_bill_code FOREIGN KEY (bill_code_id) REFERENCES bill_codes (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_assignment_dates CHECK (start_date <= end_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def ensure_role_id_column(db):
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(project_bill_codes)")
        if any(c["name"] == "role_id" for c in cols):
            print("`project_bill_codes.role_id` already present — nothing to add.")
        else:
            print("`project_bill_codes.role_id` missing — adding it now.")
            db.execute_write("ALTER TABLE project_bill_codes ADD COLUMN role_id TEXT REFERENCES roles(id) ON DELETE SET NULL")
            db.commit()
        db.executescript(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_project_bill_codes_project_role ON project_bill_codes(project_id, role_id);"
        )
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'project_bill_codes' AND column_name = 'role_id'
            """
        )
        if row and int(row["n"]) > 0:
            print("`project_bill_codes.role_id` already present — nothing to add.")
            return
        print("`project_bill_codes.role_id` missing — adding it now.")
        db.execute_write("ALTER TABLE project_bill_codes ADD COLUMN role_id CHAR(36) NULL")
        db.execute_write("ALTER TABLE project_bill_codes ADD UNIQUE KEY uq_project_bill_codes_project_role (project_id, role_id)")
        db.execute_write(
            "ALTER TABLE project_bill_codes ADD CONSTRAINT fk_project_bill_codes_role FOREIGN KEY (role_id) "
            "REFERENCES roles (id) ON DELETE SET NULL ON UPDATE CASCADE"
        )
        db.commit()


def main():
    print(f"Setting up project assignments for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_role_id_column(db)
        if db.engine == "sqlite":
            db.executescript(CREATE_SQLITE)
        else:
            db.execute_write(CREATE_MYSQL)
            db.commit()
    print("`project_assignments` table ready. Done.")


if __name__ == "__main__":
    main()

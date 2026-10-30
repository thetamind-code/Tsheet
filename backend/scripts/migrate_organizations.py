"""
Migration for organizations: creates the `organizations` master-data table and
adds `projects.organization_id` (which organization a project belongs to).
schema_*.sql only run on a brand-new database, so an already-running
deployment needs this once. Safe to re-run.

Usage:
    python -m scripts.migrate_organizations
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

CREATE_SQLITE = """
CREATE TABLE IF NOT EXISTS organizations (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    description         TEXT,
    is_active           INTEGER NOT NULL DEFAULT 1,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
"""

CREATE_MYSQL = """
CREATE TABLE IF NOT EXISTS organizations (
    id                  CHAR(36)     NOT NULL,
    name                VARCHAR(255) NOT NULL,
    description         VARCHAR(500) NULL,
    is_active           TINYINT(1)   NOT NULL DEFAULT 1,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_organizations_name (name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def ensure_project_column(db):
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(projects)")
        if any(c["name"] == "organization_id" for c in cols):
            print("`projects.organization_id` already present — nothing to add.")
        else:
            print("`projects.organization_id` missing — adding it now.")
            db.execute_write("ALTER TABLE projects ADD COLUMN organization_id TEXT REFERENCES organizations(id) ON DELETE SET NULL")
            db.commit()
        db.executescript("CREATE INDEX IF NOT EXISTS idx_projects_organization_id ON projects(organization_id);")
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'projects' AND column_name = 'organization_id'
            """
        )
        if row and int(row["n"]) > 0:
            print("`projects.organization_id` already present — nothing to add.")
            return
        print("`projects.organization_id` missing — adding it now.")
        db.execute_write("ALTER TABLE projects ADD COLUMN organization_id CHAR(36) NULL")
        db.execute_write("ALTER TABLE projects ADD KEY idx_projects_organization_id (organization_id)")
        db.execute_write(
            "ALTER TABLE projects ADD CONSTRAINT fk_projects_organization FOREIGN KEY (organization_id) "
            "REFERENCES organizations (id) ON DELETE SET NULL ON UPDATE CASCADE"
        )
        db.commit()


def main():
    print(f"Setting up organizations for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(CREATE_SQLITE)
        else:
            db.execute_write(CREATE_MYSQL)
            db.commit()
        ensure_project_column(db)
    print("`organizations` ready. Done.")


if __name__ == "__main__":
    main()

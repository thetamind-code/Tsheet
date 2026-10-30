"""
Migration: creates the connector tables - `connectors` (saved data-source definitions that
import projects) and `connector_runs` (a log of every run). schema_*.sql only run on a
brand-new database, so an existing deployment needs this once. Safe to re-run.

Usage:
    python -m scripts.migrate_connectors
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = """
-- Connectors: saved data-source definitions (file / http) that import projects, plus a log of every run.
CREATE TABLE IF NOT EXISTS connectors (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    source_type         TEXT NOT NULL CHECK (source_type IN ('file', 'http')),
    config              TEXT NOT NULL DEFAULT '{}',
    mapping             TEXT NOT NULL DEFAULT '{}',
    on_duplicate        TEXT NOT NULL CHECK (on_duplicate IN ('skip', 'fail')) DEFAULT 'skip',
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS connector_runs (
    id                  TEXT PRIMARY KEY,
    connector_id        TEXT NOT NULL REFERENCES connectors(id) ON DELETE CASCADE,
    status              TEXT NOT NULL,
    started_at          TEXT NOT NULL,
    finished_at         TEXT,
    source_rows         INTEGER NOT NULL DEFAULT 0,
    created             INTEGER NOT NULL DEFAULT 0,
    skipped             INTEGER NOT NULL DEFAULT 0,
    failed              INTEGER NOT NULL DEFAULT 0,
    bill_codes_added    INTEGER NOT NULL DEFAULT 0,
    bill_codes_created  INTEGER NOT NULL DEFAULT 0,
    report              TEXT,
    triggered_by        TEXT REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_connector_runs_connector_id ON connector_runs(connector_id);
"""

MYSQL = [
    """CREATE TABLE IF NOT EXISTS connectors (
    id                  CHAR(36)     NOT NULL,
    name                VARCHAR(150) NOT NULL,
    source_type         VARCHAR(10)  NOT NULL,
    config              MEDIUMTEXT   NOT NULL,
    mapping             MEDIUMTEXT   NOT NULL,
    on_duplicate        VARCHAR(10)  NOT NULL DEFAULT 'skip',
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    CONSTRAINT fk_connectors_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS connector_runs (
    id                  CHAR(36)     NOT NULL,
    connector_id        CHAR(36)     NOT NULL,
    status              VARCHAR(12)  NOT NULL,
    started_at          DATETIME(6)  NOT NULL,
    finished_at         DATETIME(6)  NULL,
    source_rows         INT          NOT NULL DEFAULT 0,
    created             INT          NOT NULL DEFAULT 0,
    skipped             INT          NOT NULL DEFAULT 0,
    failed              INT          NOT NULL DEFAULT 0,
    bill_codes_added    INT          NOT NULL DEFAULT 0,
    bill_codes_created  INT          NOT NULL DEFAULT 0,
    report              LONGTEXT     NULL,
    triggered_by        CHAR(36)     NULL,
    PRIMARY KEY (id),
    KEY idx_connector_runs_connector_id (connector_id),
    CONSTRAINT fk_connector_runs_connector FOREIGN KEY (connector_id) REFERENCES connectors (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_connector_runs_user FOREIGN KEY (triggered_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
]


def main():
    print(f"Setting up connector tables for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(SQLITE)
        else:
            for statement in MYSQL:
                db.execute_write(statement)
            db.commit()
    print("Connector tables ready. Done.")


if __name__ == "__main__":
    main()

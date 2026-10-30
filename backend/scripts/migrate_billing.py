"""
Migration: creates the billing tables - `project_billing_settings` (Time &
Material or Fixed Price per project), `billing_runs` (an invoice draft for a
project and period) and `billing_lines` (effort, fixed-price, expense and
adjustment lines). schema_*.sql only run on a brand-new database, so an
existing deployment needs this once. Safe to re-run.

Usage:
    python -m scripts.migrate_billing
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = """
-- Billing: per-project billing model, billing runs (invoice drafts) and their lines.
CREATE TABLE IF NOT EXISTS project_billing_settings (
    project_id          TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    billing_model       TEXT NOT NULL CHECK (billing_model IN ('time_material', 'fixed_price')) DEFAULT 'time_material',
    fixed_price         REAL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS billing_runs (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    period_start        TEXT NOT NULL,
    period_end          TEXT NOT NULL,
    billing_model       TEXT NOT NULL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    status              TEXT NOT NULL CHECK (status IN ('draft', 'ready', 'invoiced')) DEFAULT 'draft',
    invoice_ref         TEXT,
    notes               TEXT,
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    ready_at            TEXT,
    invoiced_at         TEXT
);
CREATE INDEX IF NOT EXISTS idx_billing_runs_project_id ON billing_runs(project_id);

CREATE TABLE IF NOT EXISTS billing_lines (
    id                  TEXT PRIMARY KEY,
    run_id              TEXT NOT NULL REFERENCES billing_runs(id) ON DELETE CASCADE,
    kind                TEXT NOT NULL CHECK (kind IN ('effort', 'fixed', 'expense', 'adjustment')),
    description         TEXT NOT NULL,
    line_date           TEXT,
    user_id             TEXT REFERENCES users(id) ON DELETE SET NULL,
    user_name           TEXT,
    bill_code           TEXT,
    hours               REAL,
    rate                REAL,
    cost                REAL,
    markup_pct          REAL,
    amount              REAL NOT NULL DEFAULT 0,
    sort_order          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_billing_lines_run_id ON billing_lines(run_id);
"""

MYSQL = [
    """CREATE TABLE IF NOT EXISTS project_billing_settings (
    project_id          CHAR(36)     NOT NULL,
    billing_model       VARCHAR(20)  NOT NULL DEFAULT 'time_material',
    fixed_price         DECIMAL(14,2) NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (project_id),
    CONSTRAINT fk_billing_settings_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS billing_runs (
    id                  CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    period_start        DATE         NOT NULL,
    period_end          DATE         NOT NULL,
    billing_model       VARCHAR(20)  NOT NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    status              VARCHAR(10)  NOT NULL DEFAULT 'draft',
    invoice_ref         VARCHAR(100) NULL,
    notes               TEXT         NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    ready_at            DATETIME(6)  NULL,
    invoiced_at         DATETIME(6)  NULL,
    PRIMARY KEY (id),
    KEY idx_billing_runs_project_id (project_id),
    CONSTRAINT fk_billing_runs_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_billing_runs_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS billing_lines (
    id                  CHAR(36)     NOT NULL,
    run_id              CHAR(36)     NOT NULL,
    kind                VARCHAR(12)  NOT NULL,
    description         VARCHAR(500) NOT NULL,
    line_date           DATE         NULL,
    user_id             CHAR(36)     NULL,
    user_name           VARCHAR(200) NULL,
    bill_code           VARCHAR(100) NULL,
    hours               DECIMAL(10,2) NULL,
    rate                DECIMAL(14,2) NULL,
    cost                DECIMAL(14,2) NULL,
    markup_pct          DECIMAL(7,2) NULL,
    amount              DECIMAL(14,2) NOT NULL DEFAULT 0,
    sort_order          INT          NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_billing_lines_run_id (run_id),
    CONSTRAINT fk_billing_lines_run FOREIGN KEY (run_id) REFERENCES billing_runs (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
]


def main():
    print(f"Setting up billing tables for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(SQLITE)
        else:
            for statement in MYSQL:
                db.execute_write(statement)
            db.commit()
    print("Billing tables ready. Done.")


if __name__ == "__main__":
    main()

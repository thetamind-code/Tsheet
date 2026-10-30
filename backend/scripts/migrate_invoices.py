"""
Migration: creates the invoicing tables - `invoices` (one per Ready billing run it
was created from) and `invoice_items` (a snapshot of what is billed). Run it after
migrate_billing. schema_*.sql only run on a brand-new database, so an existing
deployment needs this once. Safe to re-run.

Usage:
    python -m scripts.migrate_invoices
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = """
-- Invoicing: an invoice is created from a Ready billing run; its items are a snapshot of what is billed.
CREATE TABLE IF NOT EXISTS invoices (
    id                  TEXT PRIMARY KEY,
    invoice_number      TEXT NOT NULL UNIQUE,
    run_id              TEXT NOT NULL REFERENCES billing_runs(id) ON DELETE CASCADE,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    project_name        TEXT NOT NULL,
    issuer_name         TEXT,
    bill_to_name        TEXT NOT NULL,
    bill_to_address     TEXT,
    issue_date          TEXT NOT NULL,
    due_date            TEXT NOT NULL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    status              TEXT NOT NULL CHECK (status IN ('issued', 'paid', 'void')) DEFAULT 'issued',
    tax_pct             REAL NOT NULL DEFAULT 0,
    subtotal            REAL NOT NULL DEFAULT 0,
    tax_amount          REAL NOT NULL DEFAULT 0,
    total               REAL NOT NULL DEFAULT 0,
    notes               TEXT,
    paid_at             TEXT,
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoices_project_id ON invoices(project_id);
CREATE INDEX IF NOT EXISTS idx_invoices_run_id ON invoices(run_id);

CREATE TABLE IF NOT EXISTS invoice_items (
    id                  TEXT PRIMARY KEY,
    invoice_id          TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    kind                TEXT NOT NULL,
    description         TEXT NOT NULL,
    quantity            REAL NOT NULL DEFAULT 1,
    unit                TEXT,
    unit_price          REAL NOT NULL DEFAULT 0,
    amount              REAL NOT NULL DEFAULT 0,
    sort_order          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_invoice_items_invoice_id ON invoice_items(invoice_id);
"""

MYSQL = [
    """CREATE TABLE IF NOT EXISTS invoices (
    id                  CHAR(36)     NOT NULL,
    invoice_number      VARCHAR(40)  NOT NULL,
    run_id              CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    project_name        VARCHAR(255) NOT NULL,
    issuer_name         VARCHAR(255) NULL,
    bill_to_name        VARCHAR(255) NOT NULL,
    bill_to_address     TEXT         NULL,
    issue_date          DATE         NOT NULL,
    due_date            DATE         NOT NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    status              VARCHAR(10)  NOT NULL DEFAULT 'issued',
    tax_pct             DECIMAL(7,2) NOT NULL DEFAULT 0,
    subtotal            DECIMAL(14,2) NOT NULL DEFAULT 0,
    tax_amount          DECIMAL(14,2) NOT NULL DEFAULT 0,
    total               DECIMAL(14,2) NOT NULL DEFAULT 0,
    notes               TEXT         NULL,
    paid_at             DATE         NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_invoices_number (invoice_number),
    KEY idx_invoices_project_id (project_id),
    KEY idx_invoices_run_id (run_id),
    CONSTRAINT fk_invoices_run FOREIGN KEY (run_id) REFERENCES billing_runs (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_invoices_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_invoices_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS invoice_items (
    id                  CHAR(36)     NOT NULL,
    invoice_id          CHAR(36)     NOT NULL,
    kind                VARCHAR(12)  NOT NULL,
    description         VARCHAR(600) NOT NULL,
    quantity            DECIMAL(12,2) NOT NULL DEFAULT 1,
    unit                VARCHAR(20)  NULL,
    unit_price          DECIMAL(14,2) NOT NULL DEFAULT 0,
    amount              DECIMAL(14,2) NOT NULL DEFAULT 0,
    sort_order          INT          NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    KEY idx_invoice_items_invoice_id (invoice_id),
    CONSTRAINT fk_invoice_items_invoice FOREIGN KEY (invoice_id) REFERENCES invoices (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci""",
]


def main():
    print(f"Setting up invoicing tables for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(SQLITE)
        else:
            for statement in MYSQL:
                db.execute_write(statement)
            db.commit()
    print("Invoicing tables ready. Done.")


if __name__ == "__main__":
    main()

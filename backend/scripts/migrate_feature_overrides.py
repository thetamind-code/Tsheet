"""
Migration: per-customer feature overrides.

Creates `org_feature_overrides` (one row = "feature X is forced on/off for organization Y"; no row
means follow the plan) and adds the module features the app now enforces, each assigned to every
existing plan as enabled + default, so nothing disappears until you switch it off.

Run migrate_organizations, migrate_licensing and migrate_feature_management first. Safe to run more
than once: the table is created only if missing and a feature is added only if its key is new.

Usage:
    python -m scripts.migrate_feature_overrides
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.core.security import new_uuid, utcnow_iso
from app.db.database import get_connection

# (key, name, description) - the keys the backend and the menus check.
MODULE_FEATURES = [
    ("reports", "Reports", "Hours reports for employees and managers."),
    ("tasks", "Tasks & Milestones", "Project tasks, milestones, dependencies, Gantt view and Excel import."),
    ("budget_vs_actual", "Budget vs Actual", "Project budgets compared with actual hours and cost."),
    ("billing", "Billing", "Billing runs and cost items per project."),
    ("invoices", "Invoices", "Invoices generated from billing runs."),
    ("connectors", "Connectors", "Import projects and tasks from external systems, including scheduled runs."),
    ("project_import", "Project Import", "Bulk-create projects from an Excel file."),
    ("user_hierarchy", "User Hierarchy", "The organization / manager / project / employee tree."),
    ("approval_delegation", "Approval Delegation", "Delegate timesheet approvals to another manager."),
]

SQLITE = """
CREATE TABLE IF NOT EXISTS org_feature_overrides (
    id                  TEXT PRIMARY KEY,
    organization_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    feature_id          TEXT NOT NULL REFERENCES app_features(id) ON DELETE CASCADE,
    enabled             INTEGER NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (organization_id, feature_id)
);
CREATE INDEX IF NOT EXISTS idx_org_feature_overrides_org ON org_feature_overrides(organization_id);
"""

MYSQL = """
CREATE TABLE IF NOT EXISTS org_feature_overrides (
    id                  CHAR(36)     NOT NULL,
    organization_id     CHAR(36)     NOT NULL,
    feature_id          CHAR(36)     NOT NULL,
    enabled             TINYINT(1)   NOT NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_org_feature_overrides (organization_id, feature_id),
    KEY idx_org_feature_overrides_org (organization_id),
    CONSTRAINT fk_org_feature_overrides_org
        FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_org_feature_overrides_feature
        FOREIGN KEY (feature_id) REFERENCES app_features (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def ensure_table(db):
    if db.engine == "sqlite":
        db.executescript(SQLITE)
    else:
        db.execute_write(MYSQL)
        db.commit()


def seed_module_features(db):
    plans = db.fetch_all("SELECT id FROM license_plans")
    for key, name, description in MODULE_FEATURES:
        if db.fetch_one("SELECT id FROM app_features WHERE `key` = ?", (key,)):
            print(f"  Feature '{key}' already exists - leaving it as-is.")
            continue
        feature_id, now = new_uuid(), utcnow_iso()
        db.execute_write(
            "INSERT INTO app_features (id, `key`, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (feature_id, key, name, description, now, now),
        )
        for p in plans:
            db.execute_write(
                "INSERT INTO app_feature_plan_assignments (id, feature_id, plan_id, enabled, is_default, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (new_uuid(), feature_id, p["id"], True, True, now, now),
            )
        print(f"  Added feature '{key}' (on for {len(plans)} plan(s)).")


def main():
    print(f"Setting up per-customer feature overrides for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_table(db)
        print("Table ready.")
        seed_module_features(db)
    print("Done.")


if __name__ == "__main__":
    main()

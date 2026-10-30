"""
Migration + seed for the plan-based feature management system
(app_features / app_feature_plan_assignments).

Like migrate_licensing.py, this exists because schema_sqlite.sql /
schema_mysql.sql only run against a brand-new, empty database — an
already-running deployment needs these two tables backfilled explicitly.
Safe to run more than once: it creates each table only if missing, and
only seeds a feature (and its plan assignments) the first time that
feature's key doesn't already exist.

Requires scripts/migrate_licensing.py to have already run at least once
(this script reads license_plans by key, but never creates plans itself).

Usage:
    python -m scripts.migrate_feature_management
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.core.security import new_uuid, utcnow_iso
from app.db.database import get_connection

# Starting catalog, meant to be edited afterward from the admin panel on
# the Pricing page. `plans` lists which plan key(s) this feature starts
# assigned to, each as (enabled, is_default) — matching what the old
# license_features marketing bullets implied before this system existed.
SEED_FEATURES = [
    {
        "key": "web_app_access",
        "name": "Web App Access",
        "description": "Sign in and use Tsheet from a browser.",
        "plans": {"standard": (True, True), "premium": (True, True)},
    },
    {
        "key": "employee_manager_view",
        "name": "Employee/Manager Views",
        "description": "The standard timesheet, approvals, and reporting views.",
        "plans": {"standard": (True, True), "premium": (True, True)},
    },
    {
        "key": "mobile_app_access",
        "name": "Mobile App Access",
        "description": "Log and submit time from the mobile app.",
        "plans": {"premium": (True, True)},
    },
    {
        "key": "advanced_insights",
        "name": "Advanced Insights & Reporting",
        "description": "Enterprise-level reporting and analytics.",
        "plans": {"premium": (True, True)},
    },
]

CREATE_TABLES_SQLITE = """
CREATE TABLE IF NOT EXISTS app_features (
    id                  TEXT PRIMARY KEY,
    key                 TEXT NOT NULL UNIQUE,
    name                TEXT NOT NULL,
    description         TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_feature_plan_assignments (
    id                  TEXT PRIMARY KEY,
    feature_id          TEXT NOT NULL REFERENCES app_features(id) ON DELETE CASCADE,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    enabled             INTEGER NOT NULL DEFAULT 1,
    is_default          INTEGER NOT NULL DEFAULT 1,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (feature_id, plan_id)
);
CREATE INDEX IF NOT EXISTS idx_app_feature_plan_assignments_feature_id ON app_feature_plan_assignments(feature_id);
CREATE INDEX IF NOT EXISTS idx_app_feature_plan_assignments_plan_id ON app_feature_plan_assignments(plan_id);
"""

CREATE_TABLES_MYSQL = [
    """
    CREATE TABLE IF NOT EXISTS app_features (
        id                  CHAR(36)     NOT NULL,
        `key`               VARCHAR(100) NOT NULL,
        name                VARCHAR(255) NOT NULL,
        description         VARCHAR(1000) NULL,
        created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_app_features_key (`key`)
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS app_feature_plan_assignments (
        id                  CHAR(36)     NOT NULL,
        feature_id          CHAR(36)     NOT NULL,
        plan_id             CHAR(36)     NOT NULL,
        enabled             TINYINT(1)   NOT NULL DEFAULT 1,
        is_default          TINYINT(1)   NOT NULL DEFAULT 1,
        created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_app_feature_plan_assignments (feature_id, plan_id),
        KEY idx_app_feature_plan_assignments_feature_id (feature_id),
        KEY idx_app_feature_plan_assignments_plan_id (plan_id),
        CONSTRAINT fk_app_feature_plan_assignments_feature
            FOREIGN KEY (feature_id) REFERENCES app_features (id)
            ON DELETE CASCADE ON UPDATE CASCADE,
        CONSTRAINT fk_app_feature_plan_assignments_plan
            FOREIGN KEY (plan_id) REFERENCES license_plans (id)
            ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    """,
]


def ensure_tables(db):
    if db.engine == "sqlite":
        db.executescript(CREATE_TABLES_SQLITE)
    else:
        for statement in CREATE_TABLES_MYSQL:
            db.execute_write(statement)
        db.commit()


def seed_features(db):
    for feature_def in SEED_FEATURES:
        existing = db.fetch_one("SELECT id FROM app_features WHERE `key` = ?", (feature_def["key"],))
        if existing:
            print(f"  Feature '{feature_def['key']}' already exists — leaving its assignments as-is.")
            continue

        feature_id = new_uuid()
        now = utcnow_iso()
        db.execute_write(
            "INSERT INTO app_features (id, `key`, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (feature_id, feature_def["key"], feature_def["name"], feature_def["description"], now, now),
        )

        assigned = 0
        for plan_key, (enabled, is_default) in feature_def["plans"].items():
            plan = db.fetch_one("SELECT id FROM license_plans WHERE `key` = ?", (plan_key,))
            if not plan:
                print(f"    Skipping plan '{plan_key}' for '{feature_def['key']}' — that plan doesn't exist yet.")
                continue
            db.execute_write(
                """
                INSERT INTO app_feature_plan_assignments
                    (id, feature_id, plan_id, enabled, is_default, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (new_uuid(), feature_id, plan["id"], enabled, is_default, now, now),
            )
            assigned += 1

        print(f"  Created feature '{feature_def['key']}' assigned to {assigned} plan(s).")


def main():
    print(f"Setting up feature management tables for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_tables(db)
        print("Tables ready.")
        print("Seeding starter feature catalog (skips any feature key that already exists)...")
        seed_features(db)
    print("Done.")


if __name__ == "__main__":
    main()

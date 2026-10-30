"""
Migration: adds `bill_codes.organization_id` and `roles.organization_id` so bill codes and project roles
belong to an organization (an org admin only sees and uses their own organization's).

Existing rows are filled in from where they are already used:
  * a bill code takes the organization of the project it is attached to,
  * a role takes the organization of the project it is mapped on (project bill codes) or assigned on.
Anything unused stays NULL (= visible to the superuser only, who can assign it an organization).

Run `migrate_organizations` first. Safe to run more than once.

Usage:
    python -m scripts.migrate_bill_role_org
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def has_column(db, table: str) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == "organization_id" for c in db.fetch_all(f"PRAGMA table_info({table})"))
    row = db.fetch_one(
        "SELECT COUNT(*) AS n FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = ? AND column_name = 'organization_id'",
        (table,),
    )
    return bool(row and int(row["n"]) > 0)


def ensure_column(db, table: str) -> None:
    if has_column(db, table):
        print(f"`{table}.organization_id` already present.")
        return
    print(f"`{table}.organization_id` missing - adding it now.")
    if db.engine == "sqlite":
        db.execute_write(f"ALTER TABLE {table} ADD COLUMN organization_id TEXT REFERENCES organizations(id) ON DELETE SET NULL")
    else:
        db.execute_write(f"ALTER TABLE {table} ADD COLUMN organization_id CHAR(36) NULL")
        db.execute_write(f"ALTER TABLE {table} ADD KEY idx_{table}_organization_id (organization_id)")
        db.execute_write(
            f"ALTER TABLE {table} ADD CONSTRAINT fk_{table}_organization FOREIGN KEY (organization_id) "
            "REFERENCES organizations (id) ON DELETE SET NULL ON UPDATE CASCADE"
        )
    db.commit()


def backfill(db) -> None:
    codes = db.fetch_all(
        "SELECT pb.bill_code_id AS id, p.organization_id AS org FROM project_bill_codes pb "
        "JOIN projects p ON p.id = pb.project_id WHERE p.organization_id IS NOT NULL"
    )
    for r in codes:
        db.execute_write("UPDATE bill_codes SET organization_id = ? WHERE id = ? AND organization_id IS NULL", (r["org"], r["id"]))
    roles = db.fetch_all(
        "SELECT pb.role_id AS id, p.organization_id AS org FROM project_bill_codes pb JOIN projects p ON p.id = pb.project_id "
        "WHERE pb.role_id IS NOT NULL AND p.organization_id IS NOT NULL "
        "UNION SELECT a.role_id, p.organization_id FROM project_assignments a JOIN projects p ON p.id = a.project_id "
        "WHERE p.organization_id IS NOT NULL"
    )
    for r in roles:
        db.execute_write("UPDATE roles SET organization_id = ? WHERE id = ? AND organization_id IS NULL", (r["org"], r["id"]))
    db.commit()
    left_c = db.fetch_one("SELECT COUNT(*) AS n FROM bill_codes WHERE organization_id IS NULL")["n"]
    left_r = db.fetch_one("SELECT COUNT(*) AS n FROM roles WHERE organization_id IS NULL")["n"]
    print(f"Backfilled from usage. Still without an organization: {left_c} bill code(s), {left_r} role(s).")


def main():
    print(f"Bill code / role -> organization for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_column(db, "bill_codes")
        ensure_column(db, "roles")
        backfill(db)
    print("Done.")


if __name__ == "__main__":
    main()

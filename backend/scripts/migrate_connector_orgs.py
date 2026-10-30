"""
Migration: connectors belong to one organization. Adds `connectors.organization_id`; existing connectors get the
organization of whoever created them, else the only organization if there is exactly one; the rest stay empty
(only the superuser sees those, and sets their organization by editing them). Safe to run more than once.

Usage:
    python -m scripts.migrate_connector_orgs
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def _has_column(db) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == "organization_id" for c in db.fetch_all("PRAGMA table_info(connectors)"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = 'connectors' AND column_name = 'organization_id'"))


def main():
    print(f"connectors.organization_id for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if _has_column(db):
            print("  column already there")
        elif db.engine == "sqlite":
            db.execute_write("ALTER TABLE connectors ADD COLUMN organization_id TEXT REFERENCES organizations(id) ON DELETE SET NULL")
            print("  added organization_id")
        else:
            db.execute_write("ALTER TABLE connectors ADD COLUMN organization_id CHAR(36) NULL, ADD KEY idx_connectors_org (organization_id), "
                             "ADD CONSTRAINT fk_connectors_org FOREIGN KEY (organization_id) REFERENCES organizations (id) "
                             "ON DELETE SET NULL ON UPDATE CASCADE")
            print("  added organization_id")
        db.execute_write(
            "UPDATE connectors SET organization_id = (SELECT u.organization_id FROM users u WHERE u.id = connectors.created_by) "
            "WHERE organization_id IS NULL"
        )
        orgs = db.fetch_all("SELECT id FROM organizations")
        if len(orgs) == 1:
            db.execute_write("UPDATE connectors SET organization_id = ? WHERE organization_id IS NULL", (orgs[0]["id"],))
        db.commit()
        left = db.fetch_one("SELECT COUNT(*) AS n FROM connectors WHERE organization_id IS NULL")["n"]
        print(f"  {left} connector(s) still have no organization: the superuser can assign one by editing them.")
    print("Done.")


if __name__ == "__main__":
    main()

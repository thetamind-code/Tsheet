"""
Migration: purchases (license_orders) record which organization the license was bought for.
Adds `license_orders.organization_id` and fills it in for existing purchases from the buyer's organization.
Safe to run more than once.

Usage:
    python -m scripts.migrate_license_order_orgs
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def _has_column(db) -> bool:
    if db.engine == "sqlite":
        return any(r["name"] == "organization_id" for r in db.fetch_all("PRAGMA table_info(license_orders)"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = 'license_orders' AND column_name = 'organization_id'"))


def main():
    print(f"license_orders.organization_id for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if _has_column(db):
            print("  organization_id already there")
        elif db.engine == "sqlite":
            db.execute_write("ALTER TABLE license_orders ADD COLUMN organization_id TEXT REFERENCES organizations(id) ON DELETE SET NULL")
            db.execute_write("CREATE INDEX IF NOT EXISTS idx_license_orders_org ON license_orders(organization_id)")
            print("  added organization_id")
        else:
            db.execute_write("ALTER TABLE license_orders ADD COLUMN organization_id CHAR(36) NULL, "
                             "ADD KEY idx_license_orders_org (organization_id), "
                             "ADD CONSTRAINT fk_license_orders_org FOREIGN KEY (organization_id) REFERENCES organizations (id) "
                             "ON DELETE SET NULL ON UPDATE CASCADE")
            print("  added organization_id")
        db.execute_write(
            "UPDATE license_orders SET organization_id = (SELECT u.organization_id FROM users u WHERE u.id = license_orders.user_id) "
            "WHERE organization_id IS NULL"
        )
        db.commit()
        left = db.fetch_one("SELECT COUNT(*) AS n FROM license_orders WHERE organization_id IS NULL")["n"]
        print(f"  filled in from the buyer's organization; {left} purchase(s) still have no organization.")
    print("Done.")


if __name__ == "__main__":
    main()

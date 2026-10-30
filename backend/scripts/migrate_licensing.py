"""
Migration + seed for the licensing module (license_plans / license_prices /
license_features / license_orders / license_activation_codes /
license_code_assignments).

Like migrate_employee_comment.py, this exists because schema_sqlite.sql /
schema_mysql.sql only run against a brand-new, empty database — an
already-running deployment needs these tables (and their starting
data) backfilled explicitly. Safe to run more than once: it creates each
table only if missing, and only seeds a plan's prices/features the first
time that plan is created (re-running never overwrites prices or features
that have since changed).

This is the one-time bootstrap (tables + initial plans/features/prices).
To change prices afterward, use scripts/set_pricing.py instead — pricing is
deliberately not editable from the admin UI (see PriceUpdate's docstring),
so that script is the sanctioned way to change what a plan costs.

Usage:
    python -m scripts.migrate_licensing
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.core.security import new_uuid, utcnow_iso
from app.db.database import get_connection

# Starting data. Feature text is meant to be edited afterward from the
# admin UI; the prices below are only what a brand-new deployment starts
# with — from here on, scripts/set_pricing.py is what actually sets prices
# (this script never overwrites a plan that already exists, prices
# included). Amounts are in INR (see set_pricing.py for the conversion
# this session used and how to change them for real).
SEED_PLANS = [
    {
        "key": "standard",
        "name": "Standard License",
        "sort_order": 0,
        "prices": {
            "individual_monthly": {"price": 8500, "min_users": None},
            "individual_yearly": {"price": 76500, "min_users": None},
            "enterprise_monthly": {"price": 212500, "min_users": 25},
            "enterprise_yearly": {"price": 1912500, "min_users": 25},
        },
        "features": [
            "Web App access",
            "Employee/Manager View",
        ],
    },
    {
        "key": "premium",
        "name": "Premium License",
        "sort_order": 1,
        "prices": {
            "individual_monthly": {"price": 51000, "min_users": None},
            "individual_yearly": {"price": 382500, "min_users": None},
            "enterprise_monthly": {"price": 1275000, "min_users": 25},
            "enterprise_yearly": {"price": 9562500, "min_users": 25},
        },
        "features": [
            "All Standard features",
            "Insights at Enterprise level",
            "Mobile App Access",
        ],
    },
]

CURRENCY = "INR"

CREATE_TABLES_SQLITE = """
CREATE TABLE IF NOT EXISTS license_plans (
    id                  TEXT PRIMARY KEY,
    key                 TEXT NOT NULL UNIQUE,
    name                TEXT NOT NULL,
    sort_order          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS license_prices (
    id                  TEXT PRIMARY KEY,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    billing_type        TEXT NOT NULL CHECK (billing_type IN (
                            'individual_monthly', 'individual_yearly',
                            'enterprise_monthly', 'enterprise_yearly'
                        )),
    price               REAL NOT NULL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    min_users           INTEGER,
    payment_url         TEXT,
    updated_at          TEXT NOT NULL,
    UNIQUE (plan_id, billing_type)
);
CREATE INDEX IF NOT EXISTS idx_license_prices_plan_id ON license_prices(plan_id);
CREATE TABLE IF NOT EXISTS license_features (
    id                  TEXT PRIMARY KEY,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    text                TEXT NOT NULL,
    sort_order          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_license_features_plan_id ON license_features(plan_id);
CREATE TABLE IF NOT EXISTS license_orders (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    billing_type        TEXT NOT NULL CHECK (billing_type IN (
                            'individual_monthly', 'individual_yearly',
                            'enterprise_monthly', 'enterprise_yearly'
                        )),
    amount              REAL NOT NULL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    razorpay_order_id   TEXT NOT NULL UNIQUE,
    razorpay_payment_id TEXT,
    seats               INTEGER NOT NULL DEFAULT 1,
    status              TEXT NOT NULL CHECK (status IN ('created', 'paid', 'failed')) DEFAULT 'created',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_license_orders_user_id ON license_orders(user_id);
CREATE TABLE IF NOT EXISTS license_activation_codes (
    id                  TEXT PRIMARY KEY,
    code                TEXT NOT NULL UNIQUE,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    total_seats         INTEGER NOT NULL CHECK (total_seats >= 1),
    expires_at          TEXT NOT NULL DEFAULT '9999-12-31',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_license_activation_codes_plan_id ON license_activation_codes(plan_id);
CREATE TABLE IF NOT EXISTS license_code_assignments (
    id                  TEXT PRIMARY KEY,
    code_id             TEXT NOT NULL REFERENCES license_activation_codes(id) ON DELETE CASCADE,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assigned_at         TEXT NOT NULL,
    UNIQUE (code_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_license_code_assignments_code_id ON license_code_assignments(code_id);
CREATE INDEX IF NOT EXISTS idx_license_code_assignments_user_id ON license_code_assignments(user_id);
"""

CREATE_TABLES_MYSQL = [
    """
    CREATE TABLE IF NOT EXISTS license_plans (
        id                  CHAR(36)     NOT NULL,
        `key`               VARCHAR(50)  NOT NULL,
        name                VARCHAR(255) NOT NULL,
        sort_order          INT          NOT NULL DEFAULT 0,
        created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_license_plans_key (`key`)
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS license_prices (
        id                  CHAR(36)     NOT NULL,
        plan_id             CHAR(36)     NOT NULL,
        billing_type        ENUM('individual_monthly', 'individual_yearly', 'enterprise_monthly', 'enterprise_yearly') NOT NULL,
        price               DECIMAL(12,2) NOT NULL,
        currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
        min_users           INT          NULL,
        payment_url         VARCHAR(1000) NULL,
        updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_license_price_plan_billing (plan_id, billing_type),
        KEY idx_license_prices_plan_id (plan_id),
        CONSTRAINT fk_license_prices_plan
            FOREIGN KEY (plan_id) REFERENCES license_plans (id)
            ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS license_features (
        id                  CHAR(36)     NOT NULL,
        plan_id             CHAR(36)     NOT NULL,
        text                VARCHAR(500) NOT NULL,
        sort_order          INT          NOT NULL DEFAULT 0,
        created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        KEY idx_license_features_plan_id (plan_id),
        CONSTRAINT fk_license_features_plan
            FOREIGN KEY (plan_id) REFERENCES license_plans (id)
            ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS license_orders (
        id                  CHAR(36)     NOT NULL,
        user_id             CHAR(36)     NOT NULL,
        plan_id             CHAR(36)     NOT NULL,
        billing_type        ENUM('individual_monthly', 'individual_yearly', 'enterprise_monthly', 'enterprise_yearly') NOT NULL,
        amount              DECIMAL(12,2) NOT NULL,
        currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
        razorpay_order_id   VARCHAR(64)  NOT NULL,
        razorpay_payment_id VARCHAR(64)  NULL,
        seats               INT          NOT NULL DEFAULT 1,
        status              ENUM('created', 'paid', 'failed') NOT NULL DEFAULT 'created',
        created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_license_orders_razorpay_order_id (razorpay_order_id),
        KEY idx_license_orders_user_id (user_id),
        CONSTRAINT fk_license_orders_user
            FOREIGN KEY (user_id) REFERENCES users (id)
            ON DELETE CASCADE ON UPDATE CASCADE,
        CONSTRAINT fk_license_orders_plan
            FOREIGN KEY (plan_id) REFERENCES license_plans (id)
            ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS license_activation_codes (
        id                  CHAR(36)     NOT NULL,
        code                VARCHAR(400) NOT NULL,
        plan_id             CHAR(36)     NOT NULL,
        total_seats         INT          NOT NULL,
        expires_at          DATE         NOT NULL DEFAULT '9999-12-31',
        created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_license_activation_codes_code (code),
        KEY idx_license_activation_codes_plan_id (plan_id),
        CONSTRAINT fk_license_activation_codes_plan
            FOREIGN KEY (plan_id) REFERENCES license_plans (id)
            ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS license_code_assignments (
        id                  CHAR(36)     NOT NULL,
        code_id             CHAR(36)     NOT NULL,
        user_id             CHAR(36)     NOT NULL,
        assigned_at         DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        PRIMARY KEY (id),
        UNIQUE KEY uq_license_code_assignments_code_user (code_id, user_id),
        KEY idx_license_code_assignments_code_id (code_id),
        KEY idx_license_code_assignments_user_id (user_id),
        CONSTRAINT fk_license_code_assignments_code
            FOREIGN KEY (code_id) REFERENCES license_activation_codes (id)
            ON DELETE CASCADE ON UPDATE CASCADE,
        CONSTRAINT fk_license_code_assignments_user
            FOREIGN KEY (user_id) REFERENCES users (id)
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


def ensure_expiry_column(db):
    """CREATE TABLE IF NOT EXISTS never adds a column to a table that
    already existed before this script introduced `expires_at` — same
    story as migrate_superuser.py's is_superuser column. Existing codes
    get a far-future default so they keep working exactly as before
    (unexpiring) until someone re-registers them with a real expiry."""
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(license_activation_codes)")
        has_column = any(c["name"] == "expires_at" for c in cols)
        if has_column:
            print("`license_activation_codes.expires_at` already present — nothing to add.")
            return
        print("`license_activation_codes.expires_at` missing — adding it now (existing codes default to never-expiring).")
        db.execute_write(
            "ALTER TABLE license_activation_codes ADD COLUMN expires_at TEXT NOT NULL DEFAULT '9999-12-31'"
        )
        db.commit()
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'license_activation_codes' AND column_name = 'expires_at'
            """
        )
        if row and int(row["n"]) > 0:
            print("`license_activation_codes.expires_at` already present — nothing to add.")
            return
        print("`license_activation_codes.expires_at` missing — adding it now (existing codes default to never-expiring).")
        db.execute_write(
            "ALTER TABLE license_activation_codes ADD COLUMN expires_at DATE NOT NULL DEFAULT '9999-12-31'"
        )
        db.commit()


def ensure_seats_column(db):
    """CREATE TABLE IF NOT EXISTS never adds a column to a license_orders
    table that already existed before this script introduced `seats` —
    same story as ensure_expiry_column above. Existing paid/created orders
    all predate per-seat enterprise pricing, so they get the correct
    default of 1 (what they were actually priced at and charged for)."""
    if db.engine == "sqlite":
        cols = db.fetch_all("PRAGMA table_info(license_orders)")
        has_column = any(c["name"] == "seats" for c in cols)
        if has_column:
            print("`license_orders.seats` already present — nothing to add.")
            return
        print("`license_orders.seats` missing — adding it now (existing orders default to 1 seat).")
        db.execute_write("ALTER TABLE license_orders ADD COLUMN seats INTEGER NOT NULL DEFAULT 1")
        db.commit()
    else:
        row = db.fetch_one(
            """
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = DATABASE() AND table_name = 'license_orders' AND column_name = 'seats'
            """
        )
        if row and int(row["n"]) > 0:
            print("`license_orders.seats` already present — nothing to add.")
            return
        print("`license_orders.seats` missing — adding it now (existing orders default to 1 seat).")
        db.execute_write("ALTER TABLE license_orders ADD COLUMN seats INT NOT NULL DEFAULT 1")
        db.commit()


def seed_plans(db):
    for plan_def in SEED_PLANS:
        # `key` is backtick-quoted because it's a reserved word in MySQL —
        # see the matching comment in licensing_repo.get_plan_by_key.
        existing = db.fetch_one("SELECT id FROM license_plans WHERE `key` = ?", (plan_def["key"],))
        if existing:
            print(f"  Plan '{plan_def['key']}' already exists — leaving its prices/features as-is.")
            continue

        plan_id = new_uuid()
        now = utcnow_iso()
        db.execute_write(
            "INSERT INTO license_plans (id, `key`, name, sort_order, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (plan_id, plan_def["key"], plan_def["name"], plan_def["sort_order"], now, now),
        )

        for billing_type, price_def in plan_def["prices"].items():
            db.execute_write(
                """
                INSERT INTO license_prices (id, plan_id, billing_type, price, currency, min_users, payment_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (new_uuid(), plan_id, billing_type, price_def["price"], CURRENCY, price_def["min_users"], now),
            )

        for i, text in enumerate(plan_def["features"]):
            db.execute_write(
                "INSERT INTO license_features (id, plan_id, text, sort_order, created_at) VALUES (?, ?, ?, ?, ?)",
                (new_uuid(), plan_id, text, i, now),
            )

        print(f"  Created plan '{plan_def['key']}' with {len(plan_def['prices'])} prices and {len(plan_def['features'])} features.")


def ensure_code_column_width(db):
    """A real signed code (prefix + base64 payload + hex signature) runs
    well past 100 characters — MySQL's original VARCHAR(100) silently
    truncated longer codes instead of erroring. SQLite's TEXT has no
    length limit, so this is a MySQL-only fixup."""
    if db.engine == "sqlite":
        return
    row = db.fetch_one(
        """
        SELECT CHARACTER_MAXIMUM_LENGTH AS len FROM information_schema.columns
        WHERE table_schema = DATABASE() AND table_name = 'license_activation_codes' AND column_name = 'code'
        """
    )
    if row and int(row["len"] or 0) >= 400:
        print("`license_activation_codes.code` already wide enough — nothing to change.")
        return
    db.execute_write("ALTER TABLE license_activation_codes MODIFY COLUMN code VARCHAR(400) NOT NULL")
    db.commit()
    print("`license_activation_codes.code` widened to VARCHAR(400) (a signed code can run past 100 characters).")


def main():
    print(f"Setting up licensing tables for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_tables(db)
        print("Tables ready.")
        ensure_expiry_column(db)
        ensure_code_column_width(db)
        ensure_seats_column(db)
        print("Seeding default plans (skips any plan key that already exists)...")
        seed_plans(db)
    print("Done.")


if __name__ == "__main__":
    main()

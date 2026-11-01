"""
Creates the schema (SQLite or MySQL, per .env) and seeds exactly one
account: a Superuser, so you can log in to a brand-new database and set
everything else up (activation codes, pricing, employees, projects...)
from inside the app itself.

Usage:
    python -m scripts.init_db          # create schema + seed
    python -m scripts.init_db --reset  # drop demo tables first (SQLite only)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.core.security import hash_password, new_uuid, utcnow_iso
from app.db.database import get_connection

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "app" / "db"

#SUPERUSER_EMAIL = "super@softstudio.in"
# Production: set INIT_SUPERUSER_EMAIL / INIT_SUPERUSER_PASSWORD so the first account never has the well-known default.
import os

SUPERUSER_EMAIL = os.environ.get("INIT_SUPERUSER_EMAIL") or "super@thetamind.com"
SUPERUSER_PASSWORD = os.environ.get("INIT_SUPERUSER_PASSWORD") or "Password123!"
SUPERUSER_NAME = os.environ.get("INIT_SUPERUSER_NAME") or "Super User"


def load_schema() -> str:
    filename = "schema_sqlite.sql" if settings.DB_ENGINE == "sqlite" else "schema_mysql.sql"
    return (SCHEMA_DIR / filename).read_text()


def reset_sqlite():
    if settings.DB_ENGINE != "sqlite":
        return
    path = Path(settings.SQLITE_PATH)
    if path.exists():
        path.unlink()
        print(f"Removed existing {path}")


def seed(db):
    print("Creating the Superuser account...")

    uid = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO users (id, email, hashed_password, full_name, role,
                            manager_id, is_superuser, auth_provider, created_at, updated_at)
        VALUES (?, ?, ?, ?, 'admin', NULL, 1, 'local', ?, ?)
        """,
        (uid, SUPERUSER_EMAIL, hash_password(SUPERUSER_PASSWORD), SUPERUSER_NAME, now, now),
    )

    print("Done. This is the only account in the database — everything else")
    print("(employees, managers, projects, pricing, activation codes) is set")
    print("up from inside the app once you log in.")
    print()
    print("Superuser login:")
    print(f"  Email:    {SUPERUSER_EMAIL}")
    if os.environ.get("INIT_SUPERUSER_PASSWORD"):
        print("  Password: (the INIT_SUPERUSER_PASSWORD you set)")
    else:
        print(f"  Password: {SUPERUSER_PASSWORD}   <- default; change it straight away")


def main():
    if "--reset" in sys.argv:
        reset_sqlite()

    print(f"Initializing schema for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if settings.DB_ENGINE != "sqlite" and "--force" not in sys.argv:
            # schema_mysql.sql starts by DROPPING every table, so running this against a database that is
            # already in use would wipe it. Refuse unless the database is empty (or --force is given).
            try:
                in_use = db.fetch_one("SELECT id FROM users LIMIT 1")
            except Exception:
                in_use = None  # no users table yet: a brand-new database
            if in_use:
                print("This database already has users, and the schema script drops every table first.")
                print("Nothing was changed. To upgrade an existing database run the scripts/migrate_*.py files instead;")
                print("only add --force if you really mean to erase everything and start over.")
                return
        db.executescript(load_schema())
        print("Schema created.")

        existing = db.fetch_one("SELECT id FROM users LIMIT 1")
        if existing:
            print("Users already exist — skipping seed. Use --reset to start over (SQLite only).")
            return
        seed(db)


if __name__ == "__main__":
    main()

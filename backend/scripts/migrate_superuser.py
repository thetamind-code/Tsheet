"""
Migration for deployments whose `users` table predates the `is_superuser`
column (the flag behind the Superuser landing page — pricing, manager-role
promote/demote, and project-manager reassignment).

Same story as migrate_employee_comment.py: schema_sqlite.sql /
schema_mysql.sql only run against a brand-new, empty database, so an
already-running deployment needs this column backfilled explicitly. Safe to
run more than once — it checks for the column first and does nothing if
it's already there.

`is_superuser` is deliberately a flag on top of the existing `admin` role,
not a reuse of it: an account needs role == "admin" AND is_superuser == 1
to pass the Superuser gate (see app/dependencies.py:require_superuser), so
some admins can stay non-superusers.

This script also doubles as how you grant (or revoke) superuser status,
since there's no UI for it yet (chicken-and-egg — someone has to be the
first superuser):

Usage:
    python -m scripts.migrate_superuser
    python -m scripts.migrate_superuser --grant someone@example.com
    python -m scripts.migrate_superuser --revoke someone@example.com
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.core.security import utcnow_iso
from app.db.database import get_connection


def column_exists_mysql(db) -> bool:
    row = db.fetch_one(
        """
        SELECT COUNT(*) AS n
        FROM information_schema.columns
        WHERE table_schema = ? AND table_name = 'users' AND column_name = 'is_superuser'
        """,
        (settings.MYSQL_DATABASE,),
    )
    return bool(row and row["n"])


def column_exists_sqlite(db) -> bool:
    rows = db.fetch_all("PRAGMA table_info(users)")
    return any(r["name"] == "is_superuser" for r in rows)


def ensure_column(db) -> None:
    exists = column_exists_mysql(db) if db.engine == "mysql" else column_exists_sqlite(db)
    if exists:
        print("`users.is_superuser` already present — nothing to add.")
        return
    print("`users.is_superuser` missing — adding it now.")
    if db.engine == "mysql":
        db.execute_write("ALTER TABLE users ADD COLUMN is_superuser TINYINT(1) NOT NULL DEFAULT 0")
    else:
        db.execute_write("ALTER TABLE users ADD COLUMN is_superuser INTEGER NOT NULL DEFAULT 0")
    print("Done. `is_superuser` is now backed by the database.")


def set_superuser(db, email: str, value: bool) -> None:
    user = db.fetch_one("SELECT id, role FROM users WHERE email = ?", (email,))
    if not user:
        print(f"No user found with email '{email}' — nothing changed.")
        return
    if value and user["role"] != "admin":
        print(
            f"'{email}' has role '{user['role']}', not 'admin'. Superuser status also requires the "
            "admin role (see app/dependencies.py:require_superuser) — granting the flag anyway, but "
            "they won't pass the Superuser gate until their role is 'admin' too."
        )
    db.execute_write(
        "UPDATE users SET is_superuser = ?, updated_at = ? WHERE id = ?",
        (1 if value else 0, utcnow_iso(), user["id"]),
    )
    print(f"{'Granted' if value else 'Revoked'} superuser status for '{email}'.")


def main():
    grant_email = None
    revoke_email = None
    args = sys.argv[1:]
    if "--grant" in args:
        grant_email = args[args.index("--grant") + 1]
    if "--revoke" in args:
        revoke_email = args[args.index("--revoke") + 1]

    print(f"Checking `users.is_superuser` for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_column(db)
        if grant_email:
            set_superuser(db, grant_email, True)
        if revoke_email:
            set_superuser(db, revoke_email, False)


if __name__ == "__main__":
    main()

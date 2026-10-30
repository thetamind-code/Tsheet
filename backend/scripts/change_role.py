"""
One-off script to change a user's role directly in the database.

Exists because the API's own role endpoint — PATCH /users/{id}/role (see
app/routers/users.py:update_role) — deliberately refuses to touch an
account whose CURRENT role is "admin" ("Admin accounts can't be changed
from here."). That's an intentional guard against one admin demoting
another (or themselves) through the app. This script is the deliberate
back door for when that's actually what you want to do — e.g. an account
was set up as admin by mistake and needs to become a normal employee.

If the account being demoted also has `is_superuser = 1` (see
migrate_superuser.py), that flag is cleared too — require_superuser checks
role == "admin" AND is_superuser == 1, so leaving is_superuser set on a
non-admin account would just be a stale flag with no effect, not a
lingering privilege, but clearing it keeps the data honest.

Usage:
    python -m scripts.change_role someone@example.com employee
    python -m scripts.change_role someone@example.com manager
    python -m scripts.change_role someone@example.com admin
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.security import utcnow_iso
from app.db.database import get_connection

VALID_ROLES = ("employee", "manager", "admin")


def change_role(db, email: str, new_role: str) -> None:
    user = db.fetch_one("SELECT id, email, role, is_superuser FROM users WHERE email = ?", (email,))
    if not user:
        print(f"No user found with email '{email}' — nothing changed.")
        return

    if user["role"] == new_role:
        print(f"'{email}' already has role '{new_role}' — nothing to change.")
        return

    was_superuser = bool(user.get("is_superuser"))
    clearing_superuser = was_superuser and new_role != "admin"

    fields = {"role": new_role, "updated_at": utcnow_iso()}
    if clearing_superuser:
        fields["is_superuser"] = 0

    set_clause = ", ".join(f"{k} = ?" for k in fields)
    db.execute_write(f"UPDATE users SET {set_clause} WHERE id = ?", list(fields.values()) + [user["id"]])

    print(f"'{email}': role changed from '{user['role']}' to '{new_role}'.")
    if clearing_superuser:
        print(f"'{email}' was also a superuser — cleared that flag too (superuser requires the admin role).")


def main():
    args = sys.argv[1:]
    if len(args) != 2:
        print(__doc__)
        sys.exit(1)

    email, new_role = args
    if new_role not in VALID_ROLES:
        print(f"Unknown role '{new_role}'. Must be one of: {', '.join(VALID_ROLES)}.")
        sys.exit(1)

    with get_connection() as db:
        change_role(db, email, new_role)


if __name__ == "__main__":
    main()

"""
Migration: allow 'apple' as a sign-in provider (Sign in with Apple).

`users.auth_provider` and `oauth_accounts.provider` only accepted 'google' / 'microsoft' (a CHECK on SQLite, an ENUM
on MySQL), so the first Apple sign-in would fail with a database error. schema_*.sql already include 'apple' for new
databases; an existing deployment needs this run once. Safe to run more than once: it does nothing when 'apple' is
already accepted. Data is kept.

Usage:
    python -m scripts.migrate_apple_signin
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

# table -> (column, text to widen, widened text)
SQLITE_TARGETS = {
    "users": ("auth_provider", "IN ('local', 'google', 'microsoft')", "IN ('local', 'google', 'microsoft', 'apple')"),
    "oauth_accounts": ("provider", "IN ('google', 'microsoft')", "IN ('google', 'microsoft', 'apple')"),
}


def widen_sqlite(db):
    for table, (col, old, new) in SQLITE_TARGETS.items():
        row = db.fetch_one("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,))
        if not row:
            print(f"`{table}` doesn't exist yet, skipping.")
            continue
        if "'apple'" in row["sql"]:
            print(f"`{table}.{col}` already accepts 'apple', nothing to do.")
            continue
        if old not in row["sql"]:
            raise SystemExit(f"Unexpected definition of `{table}`, refusing to touch it:\n{row['sql']}")
        print(f"Widening `{table}.{col}` to include 'apple' (rebuilding the table, data is kept)...")
        indexes = [r["sql"] for r in db.fetch_all(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL", (table,))]
        create = row["sql"].replace(old, new, 1)
        for head in (f"CREATE TABLE IF NOT EXISTS {table}", f"CREATE TABLE {table}", f'CREATE TABLE "{table}"'):
            if create.startswith(head):
                create = f"CREATE TABLE {table}_new" + create[len(head):]
                break
        else:
            raise SystemExit(f"Couldn't read the definition of `{table}`.")
        db.executescript(
            "PRAGMA foreign_keys = OFF;\nBEGIN;\n"
            + create + ";\n"
            + f"INSERT INTO {table}_new SELECT * FROM {table};\n"
            + f"DROP TABLE {table};\nALTER TABLE {table}_new RENAME TO {table};\n"
            + "".join(i + ";\n" for i in indexes)
            + "COMMIT;\nPRAGMA foreign_keys = ON;\n"
        )
    print("Done.")


MYSQL_TARGETS = {
    "users": ("auth_provider", "ENUM('local', 'google', 'microsoft', 'apple') NOT NULL DEFAULT 'local'"),
    "oauth_accounts": ("provider", "ENUM('google', 'microsoft', 'apple') NOT NULL"),
}


def widen_mysql(db):
    for table, (col, definition) in MYSQL_TARGETS.items():
        row = db.fetch_one(
            "SELECT column_type AS ct FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?", (table, col))
        if not row:
            print(f"`{table}.{col}` doesn't exist yet, skipping.")
            continue
        if "'apple'" in str(row.get("ct") or row.get("CT") or row.get("column_type")):
            print(f"`{table}.{col}` already accepts 'apple', nothing to do.")
            continue
        print(f"Widening `{table}.{col}` to include 'apple'...")
        db.execute_write(f"ALTER TABLE {table} MODIFY {col} {definition}")
        db.commit()
    print("Done.")


def main():
    print(f"Apple sign-in migration for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            widen_sqlite(db)
        else:
            widen_mysql(db)


if __name__ == "__main__":
    main()

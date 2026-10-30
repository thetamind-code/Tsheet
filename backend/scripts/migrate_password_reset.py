"""
Migration for the `password_reset_tokens` table (the "forgot password"
feature).

Like migrate_licensing.py, this exists because schema_sqlite.sql /
schema_mysql.sql only run against a brand-new, empty database — an
already-running deployment needs this table backfilled explicitly. Safe
to run more than once: it only creates the table if missing.

Usage:
    python -m scripts.migrate_password_reset
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

CREATE_TABLE_SQLITE = """
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash          TEXT NOT NULL UNIQUE,
    expires_at          TEXT NOT NULL,
    used                INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_password_reset_tokens_user_id ON password_reset_tokens(user_id);
"""

CREATE_TABLE_MYSQL = """
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    token_hash          CHAR(64)     NOT NULL,
    expires_at          DATETIME(6)  NOT NULL,
    used                TINYINT(1)   NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_password_reset_token_hash (token_hash),
    KEY idx_password_reset_tokens_user_id (user_id),
    CONSTRAINT fk_password_reset_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
"""


def ensure_table(db):
    if db.engine == "sqlite":
        db.executescript(CREATE_TABLE_SQLITE)
    else:
        db.execute_write(CREATE_TABLE_MYSQL)
        db.commit()


def main():
    print(f"Setting up password_reset_tokens for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        ensure_table(db)
    print("Done.")


if __name__ == "__main__":
    main()

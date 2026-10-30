"""
Migration: admin-controlled notifications.

Creates `notification_settings` (which notifications are on/off, globally or per organization) and
`notification_log` (which overdue reminders were already sent). Nothing is seeded: with no row a
notification follows its built-in default, so existing behaviour is unchanged until an admin edits it.
Safe to run more than once.

Usage:
    python -m scripts.migrate_notification_settings
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection

SQLITE = """
CREATE TABLE IF NOT EXISTS notification_settings (
    id TEXT PRIMARY KEY, scope TEXT NOT NULL, type_key TEXT NOT NULL, enabled INTEGER NOT NULL,
    email_enabled INTEGER NOT NULL DEFAULT 0, params TEXT, updated_by TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (scope, type_key)
);
CREATE TABLE IF NOT EXISTS notification_log (
    id TEXT PRIMARY KEY, type_key TEXT NOT NULL, subject_key TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    send_count INTEGER NOT NULL DEFAULT 1, last_sent_at TEXT NOT NULL, UNIQUE (type_key, subject_key, user_id)
);
CREATE INDEX IF NOT EXISTS idx_notification_log_sent ON notification_log(last_sent_at);
"""

MYSQL = [
    """
CREATE TABLE IF NOT EXISTS notification_settings (
    id CHAR(36) NOT NULL, scope VARCHAR(36) NOT NULL, type_key VARCHAR(64) NOT NULL, enabled TINYINT(1) NOT NULL,
    email_enabled TINYINT(1) NOT NULL DEFAULT 0, params TEXT NULL, updated_by CHAR(36) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id), UNIQUE KEY uq_notification_settings (scope, type_key)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
""",
    """
CREATE TABLE IF NOT EXISTS notification_log (
    id CHAR(36) NOT NULL, type_key VARCHAR(64) NOT NULL, subject_key VARCHAR(100) NOT NULL, user_id CHAR(36) NOT NULL,
    send_count INT NOT NULL DEFAULT 1, last_sent_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id), UNIQUE KEY uq_notification_log (type_key, subject_key, user_id),
    KEY idx_notification_log_sent (last_sent_at),
    CONSTRAINT fk_notification_log_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
""",
]


def main():
    print(f"Setting up notification settings for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        if db.engine == "sqlite":
            db.executescript(SQLITE)
        else:
            for stmt in MYSQL:
                db.execute_write(stmt)
            db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

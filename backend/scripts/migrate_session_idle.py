"""
Migration: session control + idle timeout.
  * refresh_tokens.session_id          - one id per sign-in (kept when the refresh token rotates and carried in its
                                         access tokens), so "End session" signs the browser out at once. Existing rows
                                         get session_id = their own id; access tokens issued before this carry no id and
                                         simply run to their normal expiry.
  * organization_settings.idle_timeout_minutes - per-organization idle timeout set on the Org Settings page (NULL = never).
Safe to re-run.

Usage:
    python -m scripts.migrate_session_idle
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection


def _has_column(db, table: str, column: str) -> bool:
    if db.engine == "sqlite":
        return any(c["name"] == column for c in db.fetch_all(f"PRAGMA table_info({table})"))
    return bool(db.fetch_one(
        "SELECT 1 AS x FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?",
        (table, column)))


def main():
    print(f"session control + idle timeout for DB_ENGINE={settings.DB_ENGINE}...")
    with get_connection() as db:
        sqlite = db.engine == "sqlite"
        if not _has_column(db, "refresh_tokens", "session_id"):
            db.execute_write("ALTER TABLE refresh_tokens ADD COLUMN session_id " + ("TEXT" if sqlite else "CHAR(36) NULL"))
            print("  added refresh_tokens.session_id")
            if sqlite:
                db.execute_write("CREATE INDEX IF NOT EXISTS idx_refresh_tokens_session_id ON refresh_tokens(session_id)")
            else:
                db.execute_write("CREATE INDEX idx_refresh_tokens_session_id ON refresh_tokens (session_id)")
        db.execute_write("UPDATE refresh_tokens SET session_id = id WHERE session_id IS NULL")
        if not _has_column(db, "organization_settings", "idle_timeout_minutes"):
            db.execute_write("ALTER TABLE organization_settings ADD COLUMN idle_timeout_minutes " + ("INTEGER" if sqlite else "INT NULL"))
            print("  added organization_settings.idle_timeout_minutes")
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()

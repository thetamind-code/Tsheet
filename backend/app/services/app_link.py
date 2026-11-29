"""The address of the Tsheet web app, used by "Open Tsheet" buttons and links in emails.

Set in Product Settings (Application link). When nothing is saved there it falls back to FRONTEND_URL from the
server's .env, then to the production address. Never raises: an email must not fail because of this lookup.
"""
from typing import Optional

from app.core.config import settings
from app.db.database import Database
from app.models.product_settings import DEFAULT_APP_URL


def _from_db(db: Database) -> Optional[str]:
    from app.repositories import product_settings_repo
    stored = product_settings_repo.get_settings(db) or {}
    url = (stored.get("app_url") or "").strip().rstrip("/")
    return url or None


def get_app_url(db: Optional[Database] = None) -> str:
    """e.g. https://tsheet.thetamindlabs.com (no trailing slash)."""
    try:
        if db is not None:
            url = _from_db(db)
        else:
            from app.db.database import get_connection
            with get_connection() as conn:
                url = _from_db(conn)
        if url:
            return url
    except Exception:
        pass
    return (getattr(settings, "FRONTEND_URL", "") or DEFAULT_APP_URL).rstrip("/")

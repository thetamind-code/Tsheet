"""Background job that sends the overdue reminders (see notification_service.run_checks)."""
import logging
import threading
from typing import Optional

from app.core.config import settings
from app.db.database import get_connection
from app.services import notification_service

log = logging.getLogger("tsheet.notifications")


def run_once() -> dict[str, int]:
    with get_connection() as db:
        counts = notification_service.run_checks(db)
        db.commit()
    return counts


def start() -> Optional[threading.Event]:
    """Starts the loop; returns the event that stops it (None when switched off in settings)."""
    if not settings.NOTIFICATION_CHECKS_ENABLED:
        return None
    stop = threading.Event()

    def loop():
        stop.wait(30)  # let the app finish starting
        while not stop.is_set():
            try:
                run_once()
            except Exception:
                log.exception("Notification check failed")
            stop.wait(max(60, settings.NOTIFICATION_CHECK_INTERVAL_SECONDS))

    threading.Thread(target=loop, name="notification-checks", daemon=True).start()
    return stop

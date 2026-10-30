"""
Scheduled connector runs.

A URL / API connector can run by itself: hourly, daily, weekly or monthly, at a time given in the schedule's own
time zone (a fixed offset from UTC, so a place that changes its clocks needs its schedule re-saved twice a year).
File connectors can't be scheduled because the file has to be uploaded each time.

A small background thread (started with the app) looks for due connectors every SCHEDULER_INTERVAL_SECONDS.
A due run is *claimed* by moving `next_run_at` forward with a compare-and-set before it starts, so several
workers or app copies never run the same connector twice. A run missed while the app was down happens once on
the next check, not once per missed slot.

The run uses the connector's creator (or the superuser, if the creator is gone or no longer an admin) so the same
organization rules apply as for a manual run. After MAX_FAILURES failed runs in a row the schedule is switched off
and the creator is notified; saving the connector again switches it back on.
"""
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.core.config import settings
from app.db.database import Database, get_connection
from app.dependencies import is_admin
from app.repositories import connector_repo
from app.services import notification_service

log = logging.getLogger("tsheet.scheduler")

MAX_FAILURES = 5
_FMT = "%Y-%m-%d %H:%M:%S"


def _stamp(dt: datetime) -> str:
    """UTC, no zone suffix: sorts and compares correctly as text in SQLite and is a valid DATETIME in MySQL."""
    return dt.astimezone(timezone.utc).replace(tzinfo=None).strftime(_FMT)


def _utc(value) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.strptime(str(value)[:19].replace("T", " "), _FMT).replace(tzinfo=timezone.utc)


def next_run(*, frequency: str, time: str, weekday: int, day: int, tz_offset: int, after: datetime) -> Optional[str]:
    """The first run strictly after `after`, as a UTC stamp (None when unscheduled)."""
    if frequency == "none":
        return None
    off = timedelta(minutes=tz_offset)
    local = (after.astimezone(timezone.utc) + off).replace(tzinfo=None)
    hh, mm = int(time[:2]), int(time[3:5])
    if frequency == "hourly":
        cand = local.replace(minute=mm, second=0, microsecond=0)
        if cand <= local:
            cand += timedelta(hours=1)
    else:
        cand = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if frequency == "daily":
            if cand <= local:
                cand += timedelta(days=1)
        elif frequency == "weekly":
            cand += timedelta(days=(weekday - cand.weekday()) % 7)
            if cand <= local:
                cand += timedelta(days=7)
        else:  # monthly
            cand = cand.replace(day=day)
            if cand <= local:
                cand = (cand.replace(day=1) + timedelta(days=32)).replace(day=day)
    return _stamp((cand - off).replace(tzinfo=timezone.utc))


def schedule_values(schedule: dict, *, now: Optional[datetime] = None) -> dict:
    """Schedule settings as stored, with next_run_at worked out (and the failure state cleared)."""
    out = dict(schedule)
    out["next_run_at"] = next_run(
        frequency=schedule["frequency"], time=schedule["time"], weekday=schedule["weekday"], day=schedule["day"],
        tz_offset=schedule["tz_offset"], after=now or datetime.now(timezone.utc),
    )
    out["failures"], out["note"] = 0, None
    return out


def describe(row: dict) -> dict:
    """The stored schedule as the API returns it."""
    nxt = row.get("next_run_at")
    return {
        "frequency": row.get("schedule_frequency") or "none", "time": row.get("schedule_time") or "09:00",
        "weekday": row.get("schedule_weekday") or 0, "day": row.get("schedule_day") or 1, "tz_offset": row.get("schedule_tz_offset") or 0,
        "next_run_at": (_utc(nxt).isoformat().replace("+00:00", "Z") if nxt else None),
        "failures": row.get("schedule_failures") or 0, "note": row.get("schedule_note"),
    }


# ----------------------------------------------------------------- running ---

def _run_as(db: Database, row: dict) -> Optional[dict]:
    """The account a scheduled run acts as: the creator while they are still an admin, else the superuser."""
    user = None
    if row.get("created_by"):
        user = db.fetch_one("SELECT * FROM users WHERE id = ?", (row["created_by"],))
    if not user or not is_admin(user) or not user.get("is_active", True):
        user = db.fetch_one("SELECT * FROM users WHERE role = 'admin' AND is_superuser = 1 ORDER BY created_at LIMIT 1")
    return user


def _run_one(row: dict) -> None:
    from app.services import connector_service  # late: it imports a lot

    with get_connection() as db:
        user = _run_as(db, row)
        status = "failed"
        try:
            if not user:
                raise RuntimeError("No admin account is available to run this connector.")
            run = connector_service.run(db, user, row["id"], None, "", trigger="schedule")
            status = run.status
        except Exception as e:  # never let one connector stop the others
            db.rollback()
            log.exception("Scheduled run of connector %s failed", row["id"])
            connector_repo.add_run(
                db, connector_id=row["id"], status="failed", started_at=_stamp(datetime.now(timezone.utc)), source_rows=0, created=0,
                skipped=0, failed=0, bill_codes_added=0, bill_codes_created=0, report={"error": str(e) or e.__class__.__name__},
                triggered_by=user["id"] if user else None, trigger_kind="schedule",
            )
            db.commit()

        failures = (row.get("schedule_failures") or 0) + 1 if status == "failed" else 0
        if failures >= MAX_FAILURES:
            connector_repo.set_schedule_state(
                db, row["id"], failures=failures, next_run_at=None,
                note=f"Switched off after {failures} failed runs in a row. Check the source, then save the schedule again.",
            )
            if row.get("created_by"):
                notification_service.notify(
                    db, "connector_failed", row["created_by"],
                    f"The scheduled import \"{row['name']}\" failed {failures} times in a row and was switched off. "
                    "Open Connectors to see why and turn it back on.",
                )
        else:
            connector_repo.set_schedule_state(db, row["id"], failures=failures)
        db.commit()


def run_due(now: Optional[datetime] = None) -> int:
    """Runs every connector whose time has come. Returns how many ran."""
    now = now or datetime.now(timezone.utc)
    with get_connection() as db:
        due = connector_repo.due_schedules(db, _stamp(now))
    ran = 0
    for row in due:
        nxt = next_run(
            frequency=row["schedule_frequency"], time=row["schedule_time"], weekday=row["schedule_weekday"],
            day=row["schedule_day"], tz_offset=row["schedule_tz_offset"], after=now,
        )
        with get_connection() as db:
            if not connector_repo.claim_schedule(db, row["id"], row["next_run_at"], nxt):
                continue  # another runner got it
            db.commit()
        _run_one(row)
        ran += 1
    return ran


# --------------------------------------------------------------- the loop ---

def start() -> Optional[threading.Event]:
    """Starts the background loop; returns the event that stops it (None when switched off in settings)."""
    if not settings.SCHEDULER_ENABLED:
        return None
    stop = threading.Event()

    def loop():
        stop.wait(10)  # let the app finish starting
        while not stop.is_set():
            try:
                run_due()
            except Exception:
                log.exception("Scheduler check failed")
            stop.wait(max(10, settings.SCHEDULER_INTERVAL_SECONDS))

    threading.Thread(target=loop, name="connector-scheduler", daemon=True).start()
    return stop

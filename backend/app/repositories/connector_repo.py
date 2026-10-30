"""Raw, parameterized SQL for `connectors` and `connector_runs`."""
import json
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


_SELECT = """
    SELECT c.*, o.name AS organization_name FROM connectors c
    LEFT JOIN organizations o ON o.id = c.organization_id
"""


def list_all(db: Database, organization_id: Optional[str] = None) -> list[dict]:
    """All connectors (organization_id None) or one organization's."""
    if organization_id is None:
        return db.fetch_all(_SELECT + " ORDER BY c.name")
    return db.fetch_all(_SELECT + " WHERE c.organization_id = ? ORDER BY c.name", (organization_id,))


def get(db: Database, connector_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE c.id = ?", (connector_id,))


def get_by_name_ci(db: Database, name: str, organization_id: Optional[str] = None) -> Optional[dict]:
    """Names are unique within an organization."""
    if organization_id is None:
        return db.fetch_one("SELECT * FROM connectors WHERE LOWER(name) = LOWER(?) AND organization_id IS NULL", (name,))
    return db.fetch_one("SELECT * FROM connectors WHERE LOWER(name) = LOWER(?) AND organization_id = ?", (name, organization_id))


_SCHEDULE_COLS = ("schedule_frequency", "schedule_time", "schedule_weekday", "schedule_day", "schedule_tz_offset", "next_run_at",
                  "schedule_failures", "schedule_note")


def create(db: Database, *, organization_id: Optional[str], name: str, target: str, source_type: str, config: dict, mapping: dict, on_duplicate: str, created_by: str,
           schedule: Optional[dict] = None) -> str:
    cid, now = new_uuid(), utcnow_iso()
    sch = schedule or {}
    db.execute_write(
        "INSERT INTO connectors (id, organization_id, name, target, source_type, config, mapping, on_duplicate, created_by, created_at, updated_at, "
        + ", ".join(_SCHEDULE_COLS) + ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, " + ", ".join("?" for _ in _SCHEDULE_COLS) + ")",
        (cid, organization_id, name, target, source_type, json.dumps(config), json.dumps(mapping), on_duplicate, created_by, now, now,
         *_schedule_values(sch)),
    )
    return cid


def _schedule_values(sch: dict) -> tuple:
    return (sch.get("frequency", "none"), sch.get("time", "09:00"), sch.get("weekday", 0), sch.get("day", 1), sch.get("tz_offset", 0),
            sch.get("next_run_at"), sch.get("failures", 0), sch.get("note"))


def update(db: Database, connector_id: str, *, organization_id: Optional[str], name: str, target: str, source_type: str, config: dict, mapping: dict, on_duplicate: str,
           schedule: Optional[dict] = None) -> None:
    db.execute_write(
        "UPDATE connectors SET organization_id = ?, name = ?, target = ?, source_type = ?, config = ?, mapping = ?, on_duplicate = ?, updated_at = ?, "
        + ", ".join(f"{c} = ?" for c in _SCHEDULE_COLS) + " WHERE id = ?",
        (organization_id, name, target, source_type, json.dumps(config), json.dumps(mapping), on_duplicate, utcnow_iso(),
         *_schedule_values(schedule or {}), connector_id),
    )


def due_schedules(db: Database, now_stamp: str) -> list[dict]:
    """Connectors whose scheduled time has come."""
    return db.fetch_all(
        "SELECT * FROM connectors WHERE schedule_frequency <> 'none' AND next_run_at IS NOT NULL AND next_run_at <= ? ORDER BY next_run_at",
        (now_stamp,),
    )


def claim_schedule(db: Database, connector_id: str, current_next, new_next: str) -> bool:
    """Moves next_run_at forward only if nobody else already did: exactly one runner gets True per due run."""
    return db.execute_write(
        "UPDATE connectors SET next_run_at = ? WHERE id = ? AND next_run_at = ?", (new_next, connector_id, current_next)
    ) == 1


def set_schedule_state(db: Database, connector_id: str, *, failures: int, next_run_at=..., note=...) -> None:
    sets, params = ["schedule_failures = ?"], [failures]
    if next_run_at is not ...:
        sets.append("next_run_at = ?")
        params.append(next_run_at)
    if note is not ...:
        sets.append("schedule_note = ?")
        params.append(note)
    db.execute_write(f"UPDATE connectors SET {', '.join(sets)} WHERE id = ?", (*params, connector_id))


def delete(db: Database, connector_id: str) -> None:
    db.execute_write("DELETE FROM connector_runs WHERE connector_id = ?", (connector_id,))
    db.execute_write("DELETE FROM connectors WHERE id = ?", (connector_id,))


def add_run(db: Database, *, connector_id: str, status: str, started_at: str, source_rows: int, created: int, skipped: int,
            failed: int, bill_codes_added: int, bill_codes_created: int, report: dict, triggered_by: Optional[str],
            trigger_kind: str = "manual") -> str:
    rid = new_uuid()
    db.execute_write(
        """
        INSERT INTO connector_runs (id, connector_id, status, started_at, finished_at, source_rows, created, skipped, failed,
                                    bill_codes_added, bill_codes_created, report, triggered_by, trigger_kind)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (rid, connector_id, status, started_at, utcnow_iso(), source_rows, created, skipped, failed, bill_codes_added,
         bill_codes_created, json.dumps(report, default=str), triggered_by, trigger_kind),
    )
    return rid


_RUN_SELECT = """
    SELECT r.*, u.full_name AS triggered_by_name FROM connector_runs r
    LEFT JOIN users u ON u.id = r.triggered_by
"""


def list_runs(db: Database, connector_id: str, limit: int = 25) -> list[dict]:
    return db.fetch_all(_RUN_SELECT + " WHERE r.connector_id = ? ORDER BY r.started_at DESC LIMIT " + str(int(limit)), (connector_id,))


def last_runs(db: Database) -> dict[str, dict]:
    """Most recent run per connector."""
    rows = db.fetch_all(_RUN_SELECT + " ORDER BY r.started_at DESC")
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(r["connector_id"], r)
    return out


def get_run(db: Database, run_id: str) -> Optional[dict]:
    return db.fetch_one(_RUN_SELECT + " WHERE r.id = ?", (run_id,))

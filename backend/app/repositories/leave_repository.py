"""All SQL for leaves (raw parameterized SQL, valid on SQLite and MySQL).

Dates go in as ISO strings (SQLite stores them as text, MySQL converts them to DATE) and are turned back
into `date` objects here.
"""
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database
from app.models.leave import LeaveOut

_COLS = ("l.id, l.leave_type, l.from_date, l.to_date, l.day_part, l.days, l.reason, l.source, l.status, "
         "l.review_note, rv.full_name AS reviewed_by_name")
_FROM = "FROM leaves l LEFT JOIN users rv ON rv.id = l.reviewed_by"


def _d(v) -> date:
    return v if isinstance(v, date) and not hasattr(v, "hour") else date.fromisoformat(str(v)[:10])


def _out(m: dict) -> LeaveOut:
    return LeaveOut(
        id=m["id"], leave_type=m["leave_type"], from_date=_d(m["from_date"]), to_date=_d(m["to_date"]),
        day_part=m["day_part"], days=float(m["days"]), reason=m["reason"], source=m["source"],
        status=m["status"], review_note=m["review_note"], reviewed_by_name=m["reviewed_by_name"],
    )


def list_between(db: Database, user_id: str, from_date: date, to_date: date,
                 live_only: bool = False) -> list[LeaveOut]:
    """live_only drops rejected leaves (they don't block dates or use balance)."""
    extra = " AND l.status <> 'rejected'" if live_only else ""
    rows = db.fetch_all(
        f"SELECT {_COLS} {_FROM} WHERE l.user_id = ? AND l.from_date <= ? AND l.to_date >= ?{extra} "
        "ORDER BY l.from_date, l.id",
        (user_id, to_date.isoformat(), from_date.isoformat()),
    )
    return [_out(r) for r in rows]


def list_all(db: Database, user_id: str, live_only: bool = True) -> list[LeaveOut]:
    extra = " AND l.status <> 'rejected'" if live_only else ""
    return [_out(r) for r in db.fetch_all(f"SELECT {_COLS} {_FROM} WHERE l.user_id = ?{extra}", (user_id,))]


def get(db: Database, leave_id: str) -> Optional[LeaveOut]:
    row = db.fetch_one(f"SELECT {_COLS} {_FROM} WHERE l.id = ?", (leave_id,))
    return _out(row) if row else None


def get_row(db: Database, leave_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM leaves WHERE id = ?", (leave_id,))


def list_requests(db: Database, status: Optional[str], user_ids: Optional[set[str]],
                  from_date: Optional[date] = None, to_date: Optional[date] = None,
                  statuses: Optional[tuple] = None) -> list[dict]:
    """Leaves of the given users (None = everyone), newest first, joined with who asked."""
    where, params = [], []
    if status:
        where.append("l.status = ?")
        params.append(status)
    if statuses:
        where.append("l.status IN (%s)" % ",".join("?" * len(statuses)))
        params.extend(statuses)
    if from_date and to_date:
        where.append("l.from_date <= ? AND l.to_date >= ?")
        params.extend([to_date.isoformat(), from_date.isoformat()])
    if user_ids is not None:
        if not user_ids:
            return []
        where.append("l.user_id IN (%s)" % ",".join("?" * len(user_ids)))
        params.extend(sorted(user_ids))
    rows = db.fetch_all(
        f"SELECT {_COLS}, l.user_id, u.full_name AS user_name, u.email AS user_email, o.name AS organization_name "
        f"{_FROM} JOIN users u ON u.id = l.user_id LEFT JOIN organizations o ON o.id = u.organization_id "
        + ("WHERE " + " AND ".join(where) if where else "")
        + " ORDER BY l.from_date, l.created_at DESC, l.id", tuple(params))
    return rows


def approved_full_days(db: Database, user_id: str, from_date: date, to_date: date) -> list[tuple[date, date]]:
    """Ranges of approved FULL-day leave touching [from_date, to_date]."""
    rows = db.fetch_all(
        "SELECT from_date, to_date FROM leaves WHERE user_id = ? AND status = 'approved' AND day_part = 'full' "
        "AND from_date <= ? AND to_date >= ?", (user_id, to_date.isoformat(), from_date.isoformat()))
    return [(_d(r["from_date"]), _d(r["to_date"])) for r in rows]


def set_status(db: Database, leave_id: str, status: str, reviewer_id: Optional[str], note: Optional[str]) -> None:
    db.execute_write("UPDATE leaves SET status = ?, reviewed_by = ?, reviewed_at = ?, review_note = ? WHERE id = ?",
                     (status, reviewer_id, utcnow_iso(), note, leave_id))


def _insert(db: Database, user_id: str, org_id: Optional[str], leave_type: str, from_date: date, to_date: date,
            day_part: str, days: float, reason: Optional[str], source: str, status: str = "pending") -> str:
    leave_id = new_uuid()
    db.execute_write(
        "INSERT INTO leaves (id, user_id, organization_id, leave_type, from_date, to_date, day_part, days, reason, source, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (leave_id, user_id, org_id, leave_type, from_date.isoformat(), to_date.isoformat(), day_part, days, reason,
         source, status, utcnow_iso()),
    )
    return leave_id


def insert(db: Database, user_id: str, org_id: Optional[str], leave_type: str, from_date: date, to_date: date,
           day_part: str, days: float, reason: Optional[str], source: str, status: str = "pending") -> str:
    return _insert(db, user_id, org_id, leave_type, from_date, to_date, day_part, days, reason, source, status)


def insert_many(db: Database, user_id: str, org_id: Optional[str], rows: list[dict], source: str,
                status: str = "pending") -> None:
    for r in rows:
        _insert(db, user_id, org_id, r["leave_type"], r["from_date"], r["to_date"], r["day_part"],
                r["days"], r["reason"], source, status)


def delete(db: Database, leave_id: str, user_id: str) -> bool:
    exists = db.fetch_one("SELECT id FROM leaves WHERE id = ? AND user_id = ?", (leave_id, user_id))
    if not exists:
        return False
    db.execute_write("DELETE FROM leaves WHERE id = ? AND user_id = ?", (leave_id, user_id))
    return True


def list_for_year(db: Database, user_id: str, year: int) -> list[LeaveOut]:
    return list_between(db, user_id, date(year, 1, 1), date(year, 12, 31), live_only=True)

"""Utilization for the admin Reports tab: logged hours against capacity.

Only employees are measured. Capacity = 40 hours per person per completed week (holidays and leave are not
modelled), counted from the week the person's account was created. "Billable"
hours are those logged on a project where the person has an assignment, covering
that day, whose bill code is billable. The current (unfinished) week is left out
so a part-week never looks like low utilization.
"""
from datetime import date, datetime, timedelta

from app.db.database import Database
from app.repositories import org_report_repo
from app.services import org_scope

HOURS_PER_WEEK = 40.0


def _d(v) -> date:
    if isinstance(v, datetime):  # MySQL returns datetimes (a datetime is also a date, so check first)
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def build(db: Database, weeks: int = 12, today: date | None = None, organization_id: str | None = None) -> dict:
    today = today or date.today()
    last = _monday(today) - timedelta(weeks=1)          # last completed week
    week_starts = [last - timedelta(weeks=i) for i in range(weeks - 1, -1, -1)]
    first = week_starts[0]

    people = {p["id"]: p for p in org_report_repo.people(db)}
    if organization_id:  # an org admin sees only their organization's people
        in_org = org_scope.org_user_ids(db, organization_id)
        people = {k: v for k, v in people.items() if k in in_org}
    start_week = {pid: _monday(_d(p["created_at"])) for pid, p in people.items()}

    bill: dict[tuple, list] = {}
    for a in org_report_repo.assignment_bill_types(db):
        bill.setdefault((a["user_id"], a["project_id"]), []).append((_d(a["start_date"]), _d(a["end_date"]), a["bill_type"]))

    def is_billable(user_id: str, project_id: str, day: date) -> bool:
        return any(s <= day <= e and bt == "billable" for s, e, bt in bill.get((user_id, project_id), []))

    wk = {w: {"week_start_date": w.isoformat(), "logged_hours": 0.0, "billable_hours": 0.0, "overtime_hours": 0.0, "capacity_hours": 0.0} for w in week_starts}
    per = {pid: {"name": p["name"], "manager": p.get("manager_name") or "No manager", "logged": 0.0, "billable": 0.0, "overtime": 0.0, "capacity": 0.0}
           for pid, p in people.items()}

    for pid, sw in start_week.items():
        for w in week_starts:
            if w >= sw:
                wk[w]["capacity_hours"] += HOURS_PER_WEEK
                per[pid]["capacity"] += HOURS_PER_WEEK

    for r in org_report_repo.entries_between(db, first, last, organization_id):
        uid = r["user_id"]
        if uid not in people:
            continue
        hours = float(r["hours"] or 0)
        billable = is_billable(uid, r["project_id"], _d(r["entry_date"]))
        w = wk.get(_d(r["week_start_date"]))
        if w is None:
            continue
        w["logged_hours"] += hours
        per[uid]["logged"] += hours
        if r.get("is_overtime"):
            w["overtime_hours"] += hours
            per[uid]["overtime"] += hours
        if billable:
            w["billable_hours"] += hours
            per[uid]["billable"] += hours

    by_person = [v for v in per.values() if v["capacity"] > 0]
    mgr: dict[str, dict] = {}
    for v in by_person:
        m = mgr.setdefault(v["manager"], {"name": v["manager"], "logged": 0.0, "billable": 0.0, "overtime": 0.0, "capacity": 0.0, "people": 0})
        m["logged"] += v["logged"]; m["billable"] += v["billable"]; m["overtime"] += v["overtime"]; m["capacity"] += v["capacity"]; m["people"] += 1
    r1 = lambda x: round(x, 1)
    clean = lambda d: {k: (r1(v) if isinstance(v, float) else v) for k, v in d.items()}
    return {
        "hours_per_week": HOURS_PER_WEEK,
        "weekly": [clean(wk[w]) for w in week_starts],
        "by_person": sorted((clean({k: v for k, v in p.items() if k != "manager"}) for p in by_person), key=lambda x: x["name"]),
        "by_manager": sorted((clean(m) for m in mgr.values()), key=lambda x: x["name"]),
    }

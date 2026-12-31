"""Utilization per project.

  capacity  = hours a person could give the project: 8h per working day (Mon-Fri) inside their assignment,
              minus APPROVED leave (a half-day leave removes half a day). Someone assigned to several projects
              on the same day has that day's 8h split equally between them, so capacity is never double counted.
  logged    = effort SUBMITTED against the project: entries of submitted + approved timesheets
              (drafts and rejected timesheets don't count yet). `approved` is the approved part of it.
  utilization = logged / capacity.

Who sees which projects: the superuser all, an org admin their organization's, a manager the projects they
manage or approve timesheets for.
"""
from datetime import date, datetime, timedelta
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ConflictError, NotFoundError
from app.repositories import approval_repo, project_repo
from app.services import org_scope

HOURS_PER_DAY = 8.0


def _d(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def visible_projects(db: Database, user: dict) -> list[dict]:
    if user["role"] == "admin":
        projects = project_repo.list_projects(db)
        scope = org_scope.scope_of(user)
        return projects if scope is None else [p for p in projects if p.get("organization_id") == scope]
    mine = project_repo.list_projects(db, managed_by=user["id"])  # a manager's own projects...
    extra = set(approval_repo.projects_with_approver(db, user["id"])) - {p["id"] for p in mine}
    if extra:  # ...plus the projects they are named as a timesheet approver on
        mine += [p for p in project_repo.list_projects(db) if p["id"] in extra]
    return mine


def _in(ids) -> str:
    return ",".join("?" for _ in ids)


def build(db: Database, user: dict, start: date, end: date, project_id: Optional[str] = None) -> dict:
    if end < start:
        raise ConflictError("End date is before the start date.")
    if (end - start).days > 400:
        raise ConflictError("Pick a range of at most about 13 months.")
    projects = visible_projects(db, user)
    choices = sorted(({"id": p["id"], "name": p["name"]} for p in projects), key=lambda x: x["name"].lower())
    if project_id:
        projects = [p for p in projects if p["id"] == project_id]
        if not projects:
            raise NotFoundError("Project not found, or you don't have access to it.")
    pids = [p["id"] for p in projects]
    stats = {p["id"]: {"project_id": p["id"], "name": p["name"], "status": p["status"],
                       "capacity": 0.0, "leave": 0.0, "logged": 0.0, "approved": 0.0, "billable": 0.0, "overtime": 0.0,
                       "people": {}, "weeks": {}} for p in projects}
    if not pids:
        return {**_finish(stats, start, end), "choices": choices}

    def person(pid, uid, name):
        return stats[pid]["people"].setdefault(uid, {"user_id": uid, "name": name, "capacity": 0.0, "leave": 0.0,
                                                     "logged": 0.0, "approved": 0.0, "overtime": 0.0})

    def week(pid, d):
        return stats[pid]["weeks"].setdefault(_monday(d), {"capacity": 0.0, "leave": 0.0, "logged": 0.0, "overtime": 0.0})

    s_iso, e_iso = start.isoformat(), end.isoformat()
    base = db.fetch_all(
        f"SELECT DISTINCT user_id FROM project_assignments WHERE project_id IN ({_in(pids)}) "
        "AND start_date <= ? AND end_date >= ?", (*pids, e_iso, s_iso))
    uids = [r["user_id"] for r in base]
    names = {r["id"]: r["full_name"] for r in db.fetch_all("SELECT id, full_name FROM users")}

    # Every assignment of those people (not only the visible projects) so a day's 8h is split correctly.
    assigns: dict[str, list] = {}
    if uids:
        for a in db.fetch_all(
            f"SELECT a.user_id, a.project_id, a.start_date, a.end_date, bc.bill_type FROM project_assignments a "
            f"JOIN bill_codes bc ON bc.id = a.bill_code_id WHERE a.user_id IN ({_in(uids)}) "
            "AND a.start_date <= ? AND a.end_date >= ?", (*uids, e_iso, s_iso)):
            assigns.setdefault(a["user_id"], []).append((a["project_id"], _d(a["start_date"]), _d(a["end_date"]), a["bill_type"]))

    # Approved leave -> fraction of each day that is off.
    off: dict[tuple, float] = {}
    if uids:
        for l in db.fetch_all(
            f"SELECT user_id, from_date, to_date, day_part FROM leaves WHERE status = 'approved' "
            f"AND user_id IN ({_in(uids)}) AND from_date <= ? AND to_date >= ?", (*uids, e_iso, s_iso)):
            a, b = max(_d(l["from_date"]), start), min(_d(l["to_date"]), end)
            frac = 1.0 if l["day_part"] == "full" else 0.5
            d = a
            while d <= b:
                if d.weekday() < 5:
                    off[(l["user_id"], d)] = min(1.0, off.get((l["user_id"], d), 0.0) + frac)
                d += timedelta(days=1)

    for uid in uids:
        d = start
        while d <= end:
            if d.weekday() < 5:
                active = [a for a in assigns.get(uid, []) if a[1] <= d <= a[2]]
                for pid, *_ in active:
                    if pid in stats:
                        share = HOURS_PER_DAY / len(active)
                        lv = share * off.get((uid, d), 0.0)
                        p, w = person(pid, uid, names.get(uid, "?")), week(pid, d)
                        for tgt in (stats[pid], p):
                            tgt["capacity"] += share - lv
                            tgt["leave"] += lv
                        w["capacity"] += share - lv
                        w["leave"] += lv
            d += timedelta(days=1)

    # Submitted effort.
    rows = db.fetch_all(
        f"SELECT t.user_id, t.status, e.project_id, e.entry_date, e.hours, e.is_overtime FROM timesheet_entries e "
        f"JOIN timesheets t ON t.id = e.timesheet_id WHERE e.project_id IN ({_in(pids)}) "
        "AND t.status IN ('submitted', 'approved') AND e.entry_date >= ? AND e.entry_date <= ? AND e.hours > 0",
        (*pids, s_iso, e_iso))
    for r in rows:
        pid, uid, day, h = r["project_id"], r["user_id"], _d(r["entry_date"]), float(r["hours"] or 0)
        p = person(pid, uid, names.get(uid, "?"))
        bill = any(a[0] == pid and a[1] <= day <= a[2] and a[3] == "billable" for a in assigns.get(uid, []))
        for tgt in (stats[pid], p):
            tgt["logged"] += h
            if r["is_overtime"]:
                tgt["overtime"] += h
            if r["status"] == "approved":
                tgt["approved"] += h
        if bill:
            stats[pid]["billable"] += h
        week(pid, day)["logged"] += h
        if r["is_overtime"]:
            week(pid, day)["overtime"] += h
    return {**_finish(stats, start, end), "choices": choices}


def _pct(logged: float, cap: float) -> float:
    return round(logged / cap * 100, 1) if cap > 0 else 0.0


def _finish(stats: dict, start: date, end: date) -> dict:
    r1 = lambda x: round(x, 1)
    out, tot = [], {"capacity": 0.0, "leave": 0.0, "logged": 0.0, "approved": 0.0, "billable": 0.0, "overtime": 0.0}
    for s in stats.values():
        people = sorted(({**p, "capacity": r1(p["capacity"]), "leave": r1(p["leave"]), "logged": r1(p["logged"]),
                          "approved": r1(p["approved"]), "overtime": r1(p["overtime"]), "utilization": _pct(p["logged"], p["capacity"])}
                         for p in s["people"].values()), key=lambda x: x["name"])
        weeks = [{"week_start_date": w.isoformat(), "capacity": r1(v["capacity"]), "leave": r1(v["leave"]),
                  "logged": r1(v["logged"]), "overtime": r1(v["overtime"]), "utilization": _pct(v["logged"], v["capacity"])}
                 for w, v in sorted(s["weeks"].items())]
        if not people and not weeks and s["capacity"] == 0 and s["logged"] == 0:
            continue  # nobody on it in this period
        out.append({"project_id": s["project_id"], "name": s["name"], "status": s["status"],
                    "capacity_hours": r1(s["capacity"]), "leave_hours": r1(s["leave"]),
                    "logged_hours": r1(s["logged"]), "approved_hours": r1(s["approved"]),
                    "billable_hours": r1(s["billable"]), "overtime_hours": r1(s["overtime"]),
                    "utilization": _pct(s["logged"], s["capacity"]),
                    "people": people, "weekly": weeks})
        for k in tot:
            tot[k] += s[k]
    out.sort(key=lambda p: p["name"].lower())
    return {"from": start.isoformat(), "to": end.isoformat(), "hours_per_day": HOURS_PER_DAY,
            "totals": {"capacity_hours": r1(tot["capacity"]), "leave_hours": r1(tot["leave"]),
                       "logged_hours": r1(tot["logged"]), "approved_hours": r1(tot["approved"]),
                       "billable_hours": r1(tot["billable"]), "overtime_hours": r1(tot["overtime"]), "utilization": _pct(tot["logged"], tot["capacity"])},
            "projects": out}

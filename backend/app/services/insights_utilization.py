"""
Utilization for the conversational insights ("utilization by project role", "billable utilization per manager").

Same definitions as the Reports tab (see utilization_service): only employees are measured, capacity is 40 hours per
person per *completed* week (from the week their account was created), and billable hours are those logged on a
project where the person has an assignment covering that day whose bill code is billable.

Grouping by project role: an entry's hours belong to the role the person holds on that project that day. Their capacity
is split across the roles in proportion to where their hours went (equally across their active roles if they logged
nothing), so a person's capacity is never counted twice.
"""
from datetime import date, datetime, timedelta
from typing import Optional

from app.db.database import Database
from app.services.insights_catalog import resolve_period

HOURS_PER_WEEK = 40.0
NO_ROLE = "(no assignment)"


def _d(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _weeks(period: str, today: date) -> list[date]:
    last = _monday(today) - timedelta(weeks=1)  # the last completed week
    window = resolve_period(period, today)
    if window is None:
        first = last - timedelta(weeks=51)
    else:
        start, end = window
        first = _monday(start) if start == _monday(start) else _monday(start) + timedelta(weeks=1)
        end_monday = _monday(end) if end >= _monday(end) + timedelta(days=6) else _monday(end) - timedelta(weeks=1)
        last = min(last, end_monday)
    out, w = [], first
    while w <= last:
        out.append(w)
        w += timedelta(weeks=1)
    return out


MEASURES = {
    "utilization": ("Utilization", "%"),
    "billable_utilization": ("Billable utilization", "%"),
    "logged_hours": ("Logged hours", "h"),
    "billable_hours": ("Billable hours", "h"),
    "overtime_hours": ("Overtime hours", "h"),
    "capacity_hours": ("Capacity hours", "h"),
}


def run(db: Database, spec: dict, *, organization_id: Optional[str], today: Optional[date] = None) -> dict:
    today = today or date.today()
    weeks = _weeks(spec["period"], today)
    group = spec["group_by"]
    metric = group == ""
    if metric:
        group = "month"  # buckets are additive, so the total is the sum of the months
    dim_label = "" if metric else {"employee": "Employee", "manager": "Manager", "week": "Week", "month": "Month", "project_role": "Project role", "project": "Project"}[group]
    empty = {"dimension": dim_label, "labels": [], "series": [], "columns": [dim_label], "rows": []}
    if not weeks:
        return empty
    first, last = weeks[0], weeks[-1]

    scope_sql, scope_params = "", []
    if organization_id:
        scope_sql = " AND u.id IN (SELECT a2.user_id FROM project_assignments a2 JOIN projects p2 ON p2.id = a2.project_id WHERE p2.organization_id = ?)"
        scope_params = [organization_id]
    people = db.fetch_all(
        "SELECT u.id, u.full_name AS name, u.created_at, COALESCE(m.full_name, 'No manager') AS manager "
        "FROM users u LEFT JOIN users m ON m.id = u.manager_id WHERE u.role = 'employee' AND u.is_superuser = 0" + scope_sql,
        scope_params,
    )
    for key in ("employee", "manager"):
        needle = spec["filters"].get(key)
        if needle:
            col = "name" if key == "employee" else "manager"
            people = [p for p in people if needle.lower() in str(p[col]).lower()]
    by_id = {p["id"]: p for p in people}
    if not by_id:
        return empty
    start_week = {pid: _monday(_d(p["created_at"])) for pid, p in by_id.items()}

    proj_name = {r["id"]: r["name"] for r in db.fetch_all("SELECT id, name FROM projects")}
    assignments: dict[tuple, list] = {}
    active_roles: dict[str, set] = {}
    active_projects: dict[str, set] = {}
    for a in db.fetch_all(
        "SELECT a.user_id, a.project_id, a.start_date, a.end_date, r.name AS role, bc.bill_type "
        "FROM project_assignments a JOIN roles r ON r.id = a.role_id JOIN bill_codes bc ON bc.id = a.bill_code_id"
    ):
        if a["user_id"] not in by_id:
            continue
        s, e = _d(a["start_date"]), _d(a["end_date"])
        assignments.setdefault((a["user_id"], a["project_id"]), []).append((s, e, a["role"], a["bill_type"]))
        if s <= last + timedelta(days=6) and e >= first:
            active_roles.setdefault(a["user_id"], set()).add(a["role"])
            active_projects.setdefault(a["user_id"], set()).add(proj_name.get(a["project_id"], "Unknown"))

    def role_and_billable(uid: str, pid: str, day: date) -> tuple[str, bool]:
        hits = [(s, role, bt) for s, e, role, bt in assignments.get((uid, pid), []) if s <= day <= e]
        if not hits:
            return NO_ROLE, False
        hits.sort(key=lambda h: h[0], reverse=True)
        return hits[0][1], any(bt == "billable" for _s, _r, bt in hits)

    entry_sql = (
        "SELECT t.user_id AS user_id, t.week_start_date AS week_start_date, e.project_id AS project_id, e.entry_date AS entry_date, e.hours AS hours, e.is_overtime AS is_overtime "
        "FROM timesheet_entries e JOIN timesheets t ON t.id = e.timesheet_id "
    )
    entry_params: list = [first.isoformat(), last.isoformat()]
    where = "WHERE t.week_start_date >= ? AND t.week_start_date <= ? AND e.hours > 0"
    if organization_id:
        entry_sql += "JOIN projects p ON p.id = e.project_id "
        where += " AND p.organization_id = ?"
        entry_params.append(organization_id)
    entries = db.fetch_all(entry_sql + where, entry_params)

    # bucket -> [logged, billable, capacity, overtime]
    buckets: dict[str, list] = {}

    def month_of(w: date) -> str:
        return w.strftime("%Y-%m")

    def put(label: str, logged=0.0, billable=0.0, capacity=0.0, overtime=0.0):
        b = buckets.setdefault(label, [0.0, 0.0, 0.0, 0.0])
        b[0] += logged
        b[1] += billable
        b[2] += capacity
        b[3] += overtime

    person_week_cap = {pid: sum(HOURS_PER_WEEK for w in weeks if w >= sw) for pid, sw in start_week.items()}
    role_hours: dict[str, dict[str, list]] = {}  # person -> role -> [logged, billable]

    for r in entries:
        uid = r["user_id"]
        if uid not in by_id:
            continue
        hours = float(r["hours"] or 0)
        role, billable = role_and_billable(uid, r["project_id"], _d(r["entry_date"]))
        bh = hours if billable else 0.0
        oh = hours if r.get("is_overtime") else 0.0
        w = _d(r["week_start_date"])
        if group == "employee":
            put(by_id[uid]["name"], hours, bh, overtime=oh)
        elif group == "manager":
            put(by_id[uid]["manager"], hours, bh, overtime=oh)
        elif group == "week":
            put(w.isoformat(), hours, bh, overtime=oh)
        elif group == "month":
            put(month_of(w), hours, bh, overtime=oh)
        else:
            key = proj_name.get(r["project_id"], "Unknown") if group == "project" else role
            rh = role_hours.setdefault(uid, {}).setdefault(key, [0.0, 0.0, 0.0])
            rh[0] += hours
            rh[1] += bh
            rh[2] += oh

    if group == "employee":
        for pid, p in by_id.items():
            put(p["name"], capacity=person_week_cap[pid])
    elif group == "manager":
        for pid, p in by_id.items():
            put(p["manager"], capacity=person_week_cap[pid])
    elif group in ("week", "month"):
        for w in weeks:
            n = sum(1 for sw in start_week.values() if w >= sw)
            put(w.isoformat() if group == "week" else month_of(w), capacity=n * HOURS_PER_WEEK)
    else:
        for pid in by_id:
            cap = person_week_cap[pid]
            hours = role_hours.get(pid, {})
            total = sum(v[0] for v in hours.values())
            if total > 0:
                for role, (lg, bl, ot) in hours.items():
                    put(role, lg, bl, cap * lg / total, ot)
            else:
                roles = sorted((active_projects if group == "project" else active_roles).get(pid, set())) or [NO_ROLE]
                for role in roles:
                    put(role, capacity=cap / len(roles))

    pct = lambda a, b: round(a / b * 100, 1) if b > 0 else 0.0
    values = {
        "utilization": lambda b: pct(b[0], b[2]),
        "billable_utilization": lambda b: pct(b[1], b[2]),
        "logged_hours": lambda b: round(b[0], 1),
        "billable_hours": lambda b: round(b[1], 1),
        "capacity_hours": lambda b: round(b[2], 1),
        "overtime_hours": lambda b: round(b[3], 1),
    }
    measures = spec["measures"]
    items = [(label, b) for label, b in buckets.items() if b[2] > 0 or b[0] > 0]
    if metric:
        total = [sum(b[i] for _l, b in items) for i in range(4)]
        items = [("Total", total)]
    first_measure = values[measures[0]]
    time_dim = group in ("week", "month") and not metric
    if spec["sort"] == "value_asc":
        items.sort(key=lambda i: (first_measure(i[1]), i[0]))
    elif spec["sort"] == "label_asc" or time_dim and spec["sort"] == "chronological":
        items.sort(key=lambda i: i[0])
    else:
        items.sort(key=lambda i: (-first_measure(i[1]), i[0]))
    if spec["sort"] == "chronological" and time_dim:
        items = items[-spec["limit"]:]
    else:
        items = items[: spec["limit"]]

    labels = [i[0] for i in items]
    if metric:
        series = [{"key": m, "name": MEASURES[m][0], "unit": MEASURES[m][1], "values": [values[m](items[0][1])]} for m in measures]
        return {"dimension": "", "labels": labels, "series": series, "columns": [s["name"] for s in series], "rows": [[s["values"][0] for s in series]]}
    series = [
        {"key": m, "name": MEASURES[m][0], "unit": MEASURES[m][1], "values": [values[m](i[1]) for i in items]} for m in measures
    ]
    return {
        "dimension": dim_label,
        "labels": labels,
        "series": series,
        "columns": [dim_label] + [s["name"] for s in series],
        "rows": [[labels[i]] + [s["values"][i] for s in series] for i in range(len(labels))],
    }

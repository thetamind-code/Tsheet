"""
What the conversational insights feature is allowed to chart.

The AI model never writes SQL. It turns the user's sentence into a small *chart spec*
(dataset, measures, group_by, filters, period, chart type); this module defines the allowed
vocabulary, normalizes what the model says (aliases, wrong-case names) and rejects anything
outside it. `insights_query` then compiles a valid spec into parameterized SQL.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

CHARTS = ("bar", "column", "line", "pie", "table", "metric")
SORTS = ("value_desc", "value_asc", "label_asc", "chronological")

PERIODS = {
    "all_time": "no date limit",
    "last_7_days": "the last 7 days",
    "last_30_days": "the last 30 days",
    "last_90_days": "the last 90 days",
    "last_12_months": "the last 12 months",
    "this_week": "this week",
    "this_month": "this month",
    "last_month": "last month",
    "this_quarter": "this quarter",
    "last_quarter": "last quarter",
    "this_year": "this year",
}


class SpecError(ValueError):
    """The spec asks for something the catalog can't do (the message is shown to the user)."""


@dataclass
class Dim:
    label: str
    sql: str
    time: bool = False
    pretty: bool = False  # show values like "in_progress" as "In progress"


@dataclass
class Measure:
    label: str
    sql: str
    unit: str = ""
    sql_mysql: str = ""  # only when the SQLite and MySQL spellings differ


@dataclass
class Dataset:
    label: str
    description: str
    from_sql: str
    measures: dict[str, Measure]
    dims: dict[str, Dim]
    date_col: Optional[str] = None
    default_period: str = "all_time"
    # filter name -> (sql, allowed values or None). With allowed values it is an `IN` list; without, a case-insensitive contains.
    filters: dict[str, tuple[str, Optional[tuple[str, ...]]]] = field(default_factory=dict)
    # filter name -> (sql, how many `?` it has; each is filled with today's date)
    flags: dict[str, tuple[str, int]] = field(default_factory=dict)
    org_sql: str = ""  # restricts to an organization; uses `?` once per `org_params`
    org_params: int = 1
    custom: bool = False  # computed in Python (insights_utilization) instead of by one SELECT


_ASSIGNED_IN_ORG = "SELECT a2.user_id FROM project_assignments a2 JOIN projects p2 ON p2.id = a2.project_id WHERE p2.organization_id = ?"
_MANAGER_JOIN = "LEFT JOIN users m ON m.id = u.manager_id"
_STATUSES = ("draft", "submitted", "approved", "rejected")

DATASETS: dict[str, Dataset] = {
    "hours": Dataset(
        label="Logged hours",
        description="time entries on timesheets",
        from_sql=(
            "timesheet_entries e JOIN timesheets t ON t.id = e.timesheet_id JOIN projects p ON p.id = e.project_id "
            f"JOIN users u ON u.id = t.user_id {_MANAGER_JOIN}"
        ),
        measures={
            "hours": Measure("Hours", "SUM(e.hours)", "h"),
            "approved_hours": Measure("Approved hours", "SUM(CASE WHEN t.status = 'approved' THEN e.hours ELSE 0 END)", "h"),
            "submitted_hours": Measure("Submitted hours", "SUM(CASE WHEN t.status = 'submitted' THEN e.hours ELSE 0 END)", "h"),
            "draft_hours": Measure("Draft hours", "SUM(CASE WHEN t.status = 'draft' THEN e.hours ELSE 0 END)", "h"),
            "overtime_hours": Measure("Overtime hours", "SUM(CASE WHEN e.is_overtime = 1 THEN e.hours ELSE 0 END)", "h"),
            "billable_hours": Measure("Billable hours", "SUM(CASE WHEN EXISTS (SELECT 1 FROM project_assignments a3 JOIN bill_codes bc ON bc.id = a3.bill_code_id WHERE a3.project_id = e.project_id AND a3.user_id = t.user_id AND a3.start_date <= e.entry_date AND a3.end_date >= e.entry_date AND bc.bill_type = 'billable') THEN e.hours ELSE 0 END)", "h"),
            "non_billable_hours": Measure("Non-billable hours", "SUM(CASE WHEN EXISTS (SELECT 1 FROM project_assignments a3 JOIN bill_codes bc ON bc.id = a3.bill_code_id WHERE a3.project_id = e.project_id AND a3.user_id = t.user_id AND a3.start_date <= e.entry_date AND a3.end_date >= e.entry_date AND bc.bill_type = 'billable') THEN 0 ELSE e.hours END)", "h"),
            "billable_value": Measure(
                "Billable value (hours × bill rate)",
                "SUM(e.hours * COALESCE((SELECT a5.bill_rate FROM project_assignments a5 WHERE a5.project_id = e.project_id AND a5.user_id = t.user_id "
                "AND a5.start_date <= e.entry_date AND a5.end_date >= e.entry_date ORDER BY a5.start_date DESC LIMIT 1), 0))",
            ),
            "avg_hours_per_person": Measure("Average hours per person", "SUM(e.hours) / COUNT(DISTINCT t.user_id)", "h"),
            "avg_hours_per_entry": Measure("Average hours per entry", "AVG(e.hours)", "h"),
            "days_logged": Measure("Days with time logged", "COUNT(DISTINCT e.entry_date)"),
            "entries": Measure("Entries", "COUNT(*)"),
            "people": Measure("People", "COUNT(DISTINCT t.user_id)"),
        },
        dims={
            "project": Dim("Project", "p.name"),
            "project_role": Dim(
                "Project role",
                "COALESCE((SELECT r2.name FROM project_assignments a2 JOIN roles r2 ON r2.id = a2.role_id WHERE a2.project_id = e.project_id "
                "AND a2.user_id = t.user_id AND a2.start_date <= e.entry_date AND a2.end_date >= e.entry_date ORDER BY a2.start_date DESC LIMIT 1), '(no assignment)')",
            ),
            "client": Dim("Client", "COALESCE(p.client_name, '(none)')"),
            "employee": Dim("Employee", "u.full_name"),
            "manager": Dim("Manager", "COALESCE(m.full_name, '(none)')"),
            "status": Dim("Timesheet status", "t.status", pretty=True),
            "week": Dim("Week", "t.week_start_date", time=True),
            "month": Dim("Month", "SUBSTR(CAST(e.entry_date AS CHAR), 1, 7)", time=True),
            "day": Dim("Day", "CAST(e.entry_date AS CHAR)", time=True),
        },
        date_col="e.entry_date",
        default_period="last_90_days",
        filters={
            "status": ("t.status", _STATUSES),
            "project": ("p.name", None),
            "employee": ("u.full_name", None),
            "client": ("p.client_name", None),
            "manager": ("m.full_name", None),
        },
        org_sql="p.organization_id = ?",
    ),
    "timesheets": Dataset(
        label="Timesheets",
        description="weekly timesheets and their approval status",
        from_sql=f"timesheets t JOIN users u ON u.id = t.user_id {_MANAGER_JOIN}",
        measures={
            "timesheets": Measure("Timesheets", "COUNT(*)"),
            "people": Measure("People", "COUNT(DISTINCT t.user_id)"),
            "pending": Measure("Awaiting approval", "SUM(CASE WHEN t.status = 'submitted' THEN 1 ELSE 0 END)"),
            "not_submitted": Measure("Not submitted (draft or rejected)", "SUM(CASE WHEN t.status IN ('draft', 'rejected') THEN 1 ELSE 0 END)"),
            "approval_rate": Measure("Approval rate", "100.0 * SUM(CASE WHEN t.status = 'approved' THEN 1 ELSE 0 END) / COUNT(*)", "%"),
            "rejection_rate": Measure("Rejection rate", "100.0 * SUM(CASE WHEN t.status = 'rejected' THEN 1 ELSE 0 END) / COUNT(*)", "%"),
            "avg_approval_days": Measure(
                "Average days to approve",
                "AVG(CASE WHEN t.reviewed_at IS NOT NULL AND t.submitted_at IS NOT NULL THEN julianday(t.reviewed_at) - julianday(t.submitted_at) END)",
                " days",
                sql_mysql="AVG(CASE WHEN t.reviewed_at IS NOT NULL AND t.submitted_at IS NOT NULL THEN TIMESTAMPDIFF(SECOND, t.submitted_at, t.reviewed_at) / 86400 END)",
            ),
        },
        dims={
            "status": Dim("Status", "t.status", pretty=True),
            "employee": Dim("Employee", "u.full_name"),
            "manager": Dim("Manager", "COALESCE(m.full_name, '(none)')"),
            "week": Dim("Week", "t.week_start_date", time=True),
            "month": Dim("Month", "SUBSTR(CAST(t.week_start_date AS CHAR), 1, 7)", time=True),
        },
        date_col="t.week_start_date",
        default_period="last_90_days",
        filters={"status": ("t.status", _STATUSES), "employee": ("u.full_name", None), "manager": ("m.full_name", None)},
        org_sql=f"t.user_id IN ({_ASSIGNED_IN_ORG})",
    ),
    "users": Dataset(
        label="Users",
        description="people with accounts",
        from_sql=f"users u {_MANAGER_JOIN}",
        measures={"users": Measure("Users", "COUNT(*)")},
        dims={
            "role": Dim("Role", "CASE WHEN u.is_superuser = 1 THEN 'superuser' ELSE u.role END", pretty=True),
            "manager": Dim("Reports to", "COALESCE(m.full_name, '(none)')"),
            "joined_month": Dim("Month joined", "SUBSTR(CAST(u.created_at AS CHAR), 1, 7)", time=True),
        },
        date_col="u.created_at",
        filters={"role": ("CASE WHEN u.is_superuser = 1 THEN 'superuser' ELSE u.role END", ("employee", "manager", "admin", "superuser")), "manager": ("m.full_name", None)},
        org_sql=f"(u.organization_id = ? OR u.id IN ({_ASSIGNED_IN_ORG}))",
        org_params=2,
    ),
    "assignments": Dataset(
        label="Project assignments",
        description="who is assigned to which project, in which project role",
        from_sql=(
            "project_assignments a JOIN projects p ON p.id = a.project_id JOIN users u ON u.id = a.user_id "
            "JOIN roles r ON r.id = a.role_id JOIN bill_codes bc ON bc.id = a.bill_code_id"
        ),
        measures={
            "assignments": Measure("Assignments", "COUNT(*)"),
            "people": Measure("People", "COUNT(DISTINCT a.user_id)"),
            "avg_bill_rate": Measure("Average bill rate", "AVG(a.bill_rate)"),
            "max_bill_rate": Measure("Highest bill rate", "MAX(a.bill_rate)"),
            "min_bill_rate": Measure("Lowest bill rate", "MIN(a.bill_rate)"),
        },
        dims={
            "project_role": Dim("Project role", "r.name"),
            "project": Dim("Project", "p.name"),
            "employee": Dim("Employee", "u.full_name"),
            "client": Dim("Client", "COALESCE(p.client_name, '(none)')"),
            "bill_code": Dim("Bill code", "bc.code"),
            "bill_type": Dim("Billable or not", "bc.bill_type", pretty=True),
            "start_month": Dim("Start month", "SUBSTR(CAST(a.start_date AS CHAR), 1, 7)", time=True),
        },
        filters={
            "project": ("p.name", None),
            "employee": ("u.full_name", None),
            "client": ("p.client_name", None),
            "project_role": ("r.name", None),
            "bill_type": ("bc.bill_type", ("billable", "non_billable")),
        },
        flags={"active": ("a.start_date <= ? AND a.end_date >= ?", 2)},
        org_sql="p.organization_id = ?",
    ),
    "utilization": Dataset(
        label="Utilization",
        description="how much of capacity (40h per person per completed week) employees logged, and how much was billable; same numbers as the Reports tab",
        from_sql="",
        measures={
            "utilization": Measure("Utilization", "", "%"),
            "billable_utilization": Measure("Billable utilization", "", "%"),
            "logged_hours": Measure("Logged hours", "", "h"),
            "billable_hours": Measure("Billable hours", "", "h"),
            "capacity_hours": Measure("Capacity hours", "", "h"),
        },
        dims={
            "employee": Dim("Employee", ""),
            "manager": Dim("Manager", ""),
            "project_role": Dim("Project role", ""),
            "project": Dim("Project", ""),
            "week": Dim("Week", "", time=True),
            "month": Dim("Month", "", time=True),
        },
        default_period="last_90_days",
        filters={"employee": ("", None), "manager": ("", None)},
        custom=True,
    ),
    "invoices": Dataset(
        label="Invoices",
        description="invoices issued to clients (amounts, paid or outstanding)",
        from_sql="invoices i JOIN projects p ON p.id = i.project_id",
        measures={
            "total_invoiced": Measure("Total invoiced (incl. tax)", "SUM(i.total)"),
            "invoices": Measure("Invoices", "COUNT(*)"),
            "paid_amount": Measure("Paid", "SUM(CASE WHEN i.status = 'paid' THEN i.total ELSE 0 END)"),
            "outstanding_amount": Measure("Outstanding", "SUM(CASE WHEN i.status = 'issued' THEN i.total ELSE 0 END)"),
            "tax_amount": Measure("Tax", "SUM(i.tax_amount)"),
            "avg_invoice": Measure("Average invoice", "AVG(i.total)"),
        },
        dims={
            "project": Dim("Project", "p.name"),
            "client": Dim("Client", "COALESCE(p.client_name, '(none)')"),
            "status": Dim("Status", "i.status", pretty=True),
            "month": Dim("Month issued", "SUBSTR(CAST(i.issue_date AS CHAR), 1, 7)", time=True),
            "currency": Dim("Currency", "i.currency"),
        },
        date_col="i.issue_date",
        filters={"status": ("i.status", ("issued", "paid", "void")), "project": ("p.name", None), "client": ("p.client_name", None)},
        flags={"overdue": ("i.status = 'issued' AND i.due_date < ?", 1)},
        org_sql="p.organization_id = ?",
    ),
    "budgets": Dataset(
        label="Project budgets",
        description="project budgets (hours and amount) against the hours logged so far",
        from_sql=(
            "project_budgets b JOIN projects p ON p.id = b.project_id LEFT JOIN users m ON m.id = p.manager_id "
            "LEFT JOIN (SELECT project_id, SUM(hours) AS logged FROM timesheet_entries GROUP BY project_id) l ON l.project_id = p.id"
        ),
        measures={
            "budget_hours": Measure("Budget hours", "SUM(COALESCE(b.budget_hours, 0))", "h"),
            "logged_hours": Measure("Logged hours", "SUM(COALESCE(l.logged, 0))", "h"),
            "remaining_hours": Measure("Remaining hours", "SUM(COALESCE(b.budget_hours, 0) - COALESCE(l.logged, 0))", "h"),
            "budget_used_pct": Measure(
                "Budget used",
                "CASE WHEN SUM(COALESCE(b.budget_hours, 0)) > 0 THEN 100.0 * SUM(COALESCE(l.logged, 0)) / SUM(b.budget_hours) ELSE 0 END",
                "%",
            ),
            "budget_amount": Measure("Budget amount", "SUM(COALESCE(b.budget_amount, 0))"),
        },
        dims={
            "project": Dim("Project", "p.name"),
            "client": Dim("Client", "COALESCE(p.client_name, '(none)')"),
            "manager": Dim("Manager", "COALESCE(m.full_name, '(none)')"),
            "status": Dim("Project status", "p.status", pretty=True),
        },
        filters={"status": ("p.status", ("active", "completed", "archived")), "project": ("p.name", None), "client": ("p.client_name", None)},
        org_sql="p.organization_id = ?",
    ),
    "projects": Dataset(
        label="Projects",
        description="the projects themselves (status, client, manager)",
        from_sql="projects p LEFT JOIN users m ON m.id = p.manager_id",
        measures={"projects": Measure("Projects", "COUNT(*)"), "avg_bill_hours": Measure("Average bill hours per day", "AVG(p.bill_hours)", "h")},
        dims={
            "status": Dim("Status", "p.status", pretty=True),
            "client": Dim("Client", "COALESCE(p.client_name, '(none)')"),
            "manager": Dim("Manager", "COALESCE(m.full_name, '(none)')"),
            "start_month": Dim("Start month", "COALESCE(SUBSTR(CAST(p.start_date AS CHAR), 1, 7), '(none)')", time=True),
        },
        date_col="p.start_date",
        filters={"status": ("p.status", ("active", "completed", "archived")), "client": ("p.client_name", None), "manager": ("m.full_name", None)},
        org_sql="p.organization_id = ?",
    ),
    "tasks": Dataset(
        label="Tasks and milestones",
        description="project tasks and milestones",
        from_sql="project_tasks k JOIN projects p ON p.id = k.project_id LEFT JOIN users o ON o.id = k.owner_id",
        measures={
            "tasks": Measure("Tasks", "COUNT(*)"),
            "estimated_hours": Measure("Estimated hours", "SUM(COALESCE(k.estimated_hours, 0))", "h"),
            "completed_tasks": Measure("Completed tasks", "SUM(CASE WHEN k.status = 'done' THEN 1 ELSE 0 END)"),
            "completion_rate": Measure("Completion rate", "100.0 * SUM(CASE WHEN k.status = 'done' THEN 1 ELSE 0 END) / COUNT(*)", "%"),
        },
        dims={
            "status": Dim("Status", "k.status", pretty=True),
            "project": Dim("Project", "p.name"),
            "owner": Dim("Owner", "COALESCE(o.full_name, '(unassigned)')"),
            "type": Dim("Type", "CASE WHEN k.is_milestone = 1 THEN 'milestone' ELSE 'task' END", pretty=True),
            "due_month": Dim("Due month", "COALESCE(SUBSTR(CAST(k.due_date AS CHAR), 1, 7), '(none)')", time=True),
        },
        date_col="k.due_date",
        filters={
            "status": ("k.status", ("todo", "in_progress", "blocked", "done", "cancelled")),
            "project": ("p.name", None),
            "owner": ("o.full_name", None),
        },
        flags={"overdue": ("k.due_date < ? AND k.status IN ('todo', 'in_progress', 'blocked')", 1)},
        org_sql="p.organization_id = ?",
    ),
}

# ------------------------------- aliases -------------------------------------

_CHART_ALIASES = {
    "bar": "bar", "bars": "bar", "horizontal bar": "bar", "hbar": "bar", "bar chart": "bar",
    "column": "column", "columns": "column", "column chart": "column", "vertical bar": "column", "histogram": "column", "stacked": "column",
    "line": "line", "line chart": "line", "trend": "line", "area": "line", "time series": "line",
    "pie": "pie", "pie chart": "pie", "donut": "pie", "doughnut": "pie", "donut chart": "pie",
    "table": "table", "grid": "table", "list": "table",
    "metric": "metric", "number": "metric", "kpi": "metric", "stat": "metric", "single value": "metric", "count": "metric", "total": "metric",
    "big number": "metric", "scorecard": "metric", "value": "metric", "figure": "metric",
}
_NO_GROUP = {"none", "overall", "total", "all", "no_grouping", "single", "null", "n/a", "na"}
_DATASET_ALIASES = {
    "hour": "hours", "time": "hours", "time_entries": "hours", "timesheet_entries": "hours", "logged_hours": "hours", "entries": "hours",
    "timesheet": "timesheets", "invoice": "invoices", "billing": "invoices", "budget": "budgets", "project_budgets": "budgets", "utilisation": "utilization", "capacity": "utilization", "project": "projects", "project_list": "projects", "user": "users", "people": "users", "employees": "users", "assignment": "assignments",
    "project_assignments": "assignments", "task": "tasks", "milestones": "tasks", "project_tasks": "tasks",
}
_DIM_ALIASES = {
    "user": "employee", "person": "employee", "people": "employee", "employees": "employee", "name": "employee",
    "project_name": "project", "projects": "project", "customer": "client", "team": "manager", "reports_to": "manager",
    "weekly": "week", "monthly": "month", "daily": "day", "date": "day", "timesheet_status": "status", "state": "status",
    "project_roles": "project_role", "role_name": "project_role", "assignee": "owner", "task_status": "status",
    "created_month": "joined_month", "start": "start_month", "started": "start_month",
}
_MEASURE_ALIASES = {
    "total_hours": "hours", "sum": "hours", "revenue": "billable_value", "billing": "billable_value", "average_hours": "avg_hours_per_person", "turnaround": "avg_approval_days", "approval_time": "avg_approval_days", "days_to_approve": "avg_approval_days", "total": None, "amount": "total_invoiced", "invoiced": "total_invoiced", "unpaid": "outstanding_amount", "used": "budget_used_pct", "budget_used": "budget_used_pct", "utilisation": "utilization", "util": "utilization", "billable": "billable_hours", "utilization_percent": "utilization", "logged_hours": "hours", "approved": "approved_hours", "submitted": "submitted_hours",
    "count": None, "number": None, "total": None, "bill_rate": "avg_bill_rate", "average_bill_rate": "avg_bill_rate",
    "headcount": "people", "employees": "people", "user_count": "users", "count_of_users": "users",
    "task_count": "tasks", "assignment_count": "assignments", "timesheet_count": "timesheets",
}


def _key(v) -> str:
    return str(v or "").strip().lower().replace("-", "_").replace(" ", "_")


def _first_measure(ds: Dataset) -> str:
    return next(iter(ds.measures))


# ------------------------------ normalizing ----------------------------------

def normalize(raw: dict, today: Optional[date] = None) -> dict:
    """Turn whatever the model produced into a clean spec, or raise SpecError saying what is wrong."""
    if not isinstance(raw, dict):
        raise SpecError("The AI answer wasn't a chart description.")
    if raw.get("error"):
        raise SpecError(str(raw["error"])[:300])

    ds_key = _key(raw.get("dataset"))
    ds_key = _DATASET_ALIASES.get(ds_key, ds_key)
    if ds_key not in DATASETS:
        raise SpecError(f"I can chart {', '.join(DATASETS)} — \"{raw.get('dataset')}\" isn't one of them.")
    ds = DATASETS[ds_key]

    chart = _CHART_ALIASES.get(str(raw.get("chart") or "bar").strip().lower(), None)
    if chart is None:
        raise SpecError(f"I can draw {', '.join(CHARTS)} charts, not \"{raw.get('chart')}\".")

    measures_in = raw.get("measures", raw.get("measure"))
    if isinstance(measures_in, str):
        measures_in = [measures_in]
    measures: list[str] = []
    for m in measures_in or []:
        k = _key(m)
        k = _MEASURE_ALIASES[k] if k in _MEASURE_ALIASES and k not in ds.measures else k
        k = k or _first_measure(ds)
        if k not in ds.measures:
            raise SpecError(f"For {ds.label.lower()} I can measure: {', '.join(ds.measures)} — not \"{m}\".")
        if k not in measures:
            measures.append(k)
    measures = measures[:3] or [_first_measure(ds)]
    if chart == "pie":
        measures = measures[:1]

    group_by = _key(raw.get("group_by", raw.get("dimension")))
    group_by = _DIM_ALIASES.get(group_by, group_by) if group_by not in ds.dims else group_by
    if chart == "metric" and (not group_by or group_by in _NO_GROUP or group_by not in ds.dims):
        group_by = ""  # a single number: nothing to group by
    elif not group_by or group_by in _NO_GROUP:
        if group_by in _NO_GROUP:
            chart, group_by = "metric", ""
        else:
            raise SpecError(f"Tell me what to group {ds.label.lower()} by: {', '.join(ds.dims)}.")
    if group_by and group_by not in ds.dims:
        raise SpecError(f"{ds.label} can be grouped by {', '.join(ds.dims)} — not \"{raw.get('group_by')}\".")

    filters_in = raw.get("filters") if isinstance(raw.get("filters"), dict) else {}
    filters: dict = {}
    for name, value in filters_in.items():
        fk = _DIM_ALIASES.get(_key(name), _key(name)) if _key(name) not in ds.filters and _key(name) not in ds.flags else _key(name)
        if value in (None, "", [], False):
            continue
        if fk in ds.flags:
            if value is True or str(value).lower() in ("true", "yes", "1"):
                filters[fk] = True
            continue
        if fk not in ds.filters:
            continue  # ignore filters we don't support rather than failing the whole chart
        allowed = ds.filters[fk][1]
        values = value if isinstance(value, list) else [value]
        values = [str(v).strip().lower().replace(" ", "_") if allowed else str(v).strip() for v in values if str(v).strip()]
        if allowed:
            values = [v for v in values if v in allowed]
            if not values:
                continue
        elif len(values) > 1:
            values = values[:1]
        filters[fk] = values if allowed else values[0][:80]

    period = _key(raw.get("period") or (filters_in or {}).get("period") or "")
    if period and period not in PERIODS:
        period = ""
    period = period or ds.default_period
    if not ds.date_col and not ds.custom:
        period = "all_time"

    if chart == "metric":
        title = str(raw.get("title") or "").strip()[:120]
        return {
            "title": title or _auto_title(ds, measures, "", period), "chart": "metric", "dataset": ds_key, "measures": measures, "group_by": "",
            "filters": filters, "period": period, "sort": "value_desc", "limit": 1,
        }
    dim = ds.dims[group_by]
    sort = _key(raw.get("sort"))
    if sort not in SORTS:
        sort = "chronological" if dim.time else "value_desc"
    if chart == "line" and dim.time:
        sort = "chronological"
    try:
        limit = int(raw.get("limit") or (52 if dim.time else 10))
    except (TypeError, ValueError):
        limit = 10
    limit = max(1, min(limit, 60 if dim.time else 50))

    title = str(raw.get("title") or "").strip()[:120]
    return {
        "title": title or _auto_title(ds, measures, group_by, period),
        "chart": chart,
        "dataset": ds_key,
        "measures": measures,
        "group_by": group_by,
        "filters": filters,
        "period": period,
        "sort": sort,
        "limit": limit,
    }


def _auto_title(ds: Dataset, measures: list[str], group_by: str, period: str) -> str:
    base = " and ".join(ds.measures[m].label for m in measures)
    if group_by:
        base += f" by {ds.dims[group_by].label.lower()}"
    return base if period == "all_time" else f"{base} — {PERIODS[period]}"


# -------------------------------- periods ------------------------------------

def resolve_period(period: str, today: date) -> Optional[tuple[date, date]]:
    """(first day, last day) inclusive, or None for no limit."""
    monday = today - timedelta(days=today.weekday())
    if period == "last_7_days":
        return today - timedelta(days=6), today
    if period == "last_30_days":
        return today - timedelta(days=29), today
    if period == "last_90_days":
        return today - timedelta(days=89), today
    if period == "last_12_months":
        return today - timedelta(days=364), today
    if period == "this_week":
        return monday, monday + timedelta(days=6)
    if period == "this_month":
        first = today.replace(day=1)
        return first, (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if period == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if period in ("this_quarter", "last_quarter"):
        q_first = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
        if period == "last_quarter":
            q_first = (q_first - timedelta(days=1)).replace(day=1)
            q_first = date(q_first.year, 3 * ((q_first.month - 1) // 3) + 1, 1)
        nxt = date(q_first.year + (q_first.month + 2) // 12, (q_first.month + 2) % 12 + 1, 1)
        return q_first, nxt - timedelta(days=1)
    if period == "this_year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    return None


# -------------------------- description for the prompt -----------------------

def describe_for_prompt() -> str:
    lines = []
    for key, ds in DATASETS.items():
        filters = [f"{n}={'|'.join(allowed)}" if allowed else f"{n}=<text>" for n, (_s, allowed) in ds.filters.items()]
        filters += [f"{n}=true" for n in ds.flags]
        lines.append(
            f'- "{key}" ({ds.description}). measures: {", ".join(ds.measures)}. group_by: {", ".join(ds.dims)}. '
            f"filters: {', '.join(filters) or 'none'}. default period: {ds.default_period}."
        )
    return "\n".join(lines)

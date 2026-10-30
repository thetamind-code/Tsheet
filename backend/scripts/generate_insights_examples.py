"""
Generates the training / few-shot examples for the Advanced Insights model: many ways a person might ask for a chart,
each paired with the exact chart spec the app expects.

  python -m scripts.generate_insights_examples

Writes
  app/data/insights_examples.jsonl   one example per line: {"prompt", "previous", "spec" | "error", "split"}
                                     used at run time to show the model the most similar examples (few-shot), and by
                                     scripts/insights_eval.py to measure accuracy on the held-out "eval" split
  ../ai/training/insights_finetune.jsonl   the same examples as chat messages, for fine-tuning a model (LoRA etc.)

Every spec is checked against the catalog (insights_catalog.normalize) so the examples can never drift from what the app
accepts. Re-run this after changing the catalog (new measures, dimensions or datasets). Output is deterministic.
Add your own real questions to HANDWRITTEN below (or in app/data/insights_extra.jsonl) and re-run.
"""
import hashlib
import json
import os
import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import insights_catalog as cat
from app.services import insights_llm as llm

OUT = Path(__file__).resolve().parent.parent / "app" / "data" / "insights_examples.jsonl"
EXTRA = Path(__file__).resolve().parent.parent / "app" / "data" / "insights_extra.jsonl"
FT_OUT = Path(__file__).resolve().parent.parent.parent / "ai" / "training" / "insights_finetune.jsonl"
rnd = random.Random(7)

# ---- how people name things -------------------------------------------------------------------------------------
M: dict[str, dict[str, list[str]]] = {
    "hours": {
        "hours": ["hours", "logged hours", "hours worked", "time logged", "total hours"],
        "approved_hours": ["approved hours", "hours that were approved"],
        "submitted_hours": ["submitted hours", "hours waiting for approval"],
        "draft_hours": ["draft hours", "unsubmitted hours"],
        "billable_hours": ["billable hours", "chargeable hours"],
        "non_billable_hours": ["non-billable hours", "non billable hours", "internal hours"],
        "billable_value": ["billable value", "revenue", "billable amount", "billing value"],
        "avg_hours_per_person": ["average hours per person", "avg hours per employee", "hours per head"],
        "avg_hours_per_entry": ["average hours per entry", "average entry size"],
        "days_logged": ["days with time logged", "days logged"],
        "entries": ["time entries", "number of entries", "entry count"],
        "people": ["number of people logging time", "people who logged time"],
    },
    "timesheets": {
        "timesheets": ["timesheets", "number of timesheets", "timesheet count"],
        "people": ["people with timesheets"],
        "pending": ["timesheets awaiting approval", "pending approvals", "approval backlog"],
        "not_submitted": ["unsubmitted timesheets", "timesheets not yet submitted", "missing timesheets"],
        "approval_rate": ["approval rate", "percent approved"],
        "rejection_rate": ["rejection rate", "percent rejected"],
        "avg_approval_days": ["average days to approve", "approval turnaround", "how long approvals take", "approval time in days"],
    },
    "users": {"users": ["users", "people", "headcount", "accounts", "number of users"]},
    "assignments": {
        "assignments": ["assignments", "project assignments", "number of assignments"],
        "people": ["people assigned", "assigned people"],
        "avg_bill_rate": ["average bill rate", "avg bill rate"],
        "max_bill_rate": ["highest bill rate", "max bill rate"],
        "min_bill_rate": ["lowest bill rate", "min bill rate"],
    },
    "utilization": {
        "utilization": ["utilization", "utilisation", "capacity used", "utilization percentage"],
        "billable_utilization": ["billable utilization", "billable utilisation"],
        "logged_hours": ["logged hours against capacity", "hours logged vs capacity"],
        "billable_hours": ["billable hours against capacity"],
        "capacity_hours": ["capacity hours", "available capacity"],
    },
    "invoices": {
        "total_invoiced": ["total invoiced", "invoice totals", "invoiced amount", "amount invoiced"],
        "invoices": ["number of invoices", "invoice count"],
        "paid_amount": ["paid amount", "amount paid", "payments received"],
        "outstanding_amount": ["outstanding amount", "unpaid invoice amount", "money still owed", "receivables"],
        "tax_amount": ["tax charged", "tax amount"],
        "avg_invoice": ["average invoice value", "average invoice"],
    },
    "budgets": {
        "budget_hours": ["budget hours", "budgeted hours"],
        "logged_hours": ["hours logged against budget", "actual hours vs budget"],
        "remaining_hours": ["remaining budget hours", "hours left in budget"],
        "budget_used_pct": ["budget used", "budget consumption", "percent of budget used"],
        "budget_amount": ["budget amount", "budgeted amount"],
    },
    "projects": {"projects": ["projects", "number of projects", "project count"], "avg_bill_hours": ["average billing hours per day"]},
    "tasks": {
        "tasks": ["tasks", "number of tasks", "task count"],
        "estimated_hours": ["estimated hours", "estimated effort"],
        "completed_tasks": ["completed tasks", "finished tasks"],
        "completion_rate": ["task completion rate", "completion percentage"],
    },
}
D: dict[str, dict[str, list[str]]] = {
    "hours": {"project": ["project"], "project_role": ["project role", "role"], "client": ["client", "customer"], "employee": ["employee", "person", "user"],
              "manager": ["manager", "team"], "status": ["timesheet status", "status"], "week": ["week"], "month": ["month"], "day": ["day"]},
    "timesheets": {"status": ["status"], "employee": ["employee", "person"], "manager": ["manager", "team"], "week": ["week"], "month": ["month"]},
    "users": {"role": ["role"], "manager": ["manager", "reporting manager"], "joined_month": ["month joined", "sign-up month"]},
    "assignments": {"project_role": ["project role", "role"], "project": ["project"], "employee": ["employee", "person"], "client": ["client"],
                    "bill_code": ["bill code"], "bill_type": ["billable vs non-billable"], "start_month": ["start month"]},
    "utilization": {"employee": ["employee", "person"], "manager": ["manager", "team"], "project": ["project", "project wise"], "project_role": ["project role", "role"], "week": ["week"], "month": ["month"]},
    "invoices": {"project": ["project"], "client": ["client", "customer"], "status": ["status"], "month": ["month"], "currency": ["currency"]},
    "budgets": {"project": ["project"], "client": ["client"], "manager": ["manager"], "status": ["project status", "status"]},
    "projects": {"status": ["status"], "client": ["client"], "manager": ["manager"], "start_month": ["start month", "month started"]},
    "tasks": {"status": ["status"], "project": ["project"], "owner": ["owner", "assignee"], "type": ["type"], "due_month": ["due month"]},
}
PLURAL = {"project": "projects", "client": "clients", "customer": "customers", "employee": "employees", "person": "people", "user": "users", "manager": "managers",
          "team": "teams", "role": "roles", "project role": "project roles", "owner": "owners", "assignee": "assignees"}
PERIOD_TXT = {
    "last_7_days": ["in the last 7 days", "over the past week", "last week"],
    "last_30_days": ["for the last 30 days", "over the past 30 days"],
    "last_90_days": ["for the last 90 days", "over the past 3 months"],
    "last_12_months": ["for the last 12 months", "over the past year"],
    "this_week": ["this week"], "this_month": ["this month"], "last_month": ["last month", "for the previous month"],
    "this_quarter": ["this quarter", "for the current quarter"], "last_quarter": ["last quarter"], "this_year": ["this year", "year to date"],
    "all_time": ["all time", "overall"],
}
CHART_TXT = {"bar": ["bar chart", "bar graph", "ranked bars"], "column": ["column chart", "vertical bars"], "line": ["line chart", "trend line"],
             "pie": ["pie chart", "donut chart", "pie"], "table": ["table", "list"]}
NAMES = ["Apollo", "Phoenix", "Acme", "Globex", "Atlas", "Zeta", "Orion", "Nimbus"]
STATUS_TXT = {"approved": "approved", "rejected": "rejected", "submitted": "submitted", "draft": "draft"}


def periods_for(dataset: str) -> list[str]:
    ds = cat.DATASETS[dataset]
    return list(PERIOD_TXT) if (ds.date_col or ds.custom) else []


def good_charts(dataset: str, dim: str, measure: str) -> list[str]:
    time = cat.DATASETS[dataset].dims[dim].time
    if time:
        return ["line", "line", "column"]
    return ["bar", "bar", "column", "pie", "table"] if cat.DATASETS[dataset].measures[measure].unit != "%" else ["bar", "bar", "column", "table"]


def spec_for(dataset, measures, dim, chart, period=None, filters=None, sort=None, limit=None) -> dict:
    raw = {"dataset": dataset, "measures": measures, "group_by": dim, "chart": chart, "filters": filters or {}}
    if period:
        raw["period"] = period
    if sort:
        raw["sort"] = sort
    if limit:
        raw["limit"] = limit
    return cat.normalize(raw, date(2026, 10, 16))


def typo(text: str) -> str:
    words = text.split(" ")
    idx = [i for i, w in enumerate(words) if len(w) > 5 and w.isalpha()]
    if not idx:
        return text
    i = rnd.choice(idx)
    w = words[i]
    j = rnd.randrange(1, len(w) - 2)
    words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]
    return " ".join(words)


def casual(text: str) -> str:
    r = rnd.random()
    if r < 0.2:
        return text.lower()
    if r < 0.3:
        return text.rstrip("?.") + " please"
    if r < 0.4:
        return "show me " + text[0].lower() + text[1:]
    if r < 0.45:
        return "can you give me " + text[0].lower() + text[1:] + "?"
    return text


def generate_grid() -> list[dict]:
    out = []
    for dataset, measures in M.items():
        ds = cat.DATASETS[dataset]
        for measure, m_phr in measures.items():
            for dim, d_phr in D[dataset].items():
                for variant in range(2):
                    charts = good_charts(dataset, dim, measure)
                    chart = rnd.choice(charts)
                    explicit_chart = rnd.random() < 0.65
                    mp, dp = rnd.choice(m_phr), rnd.choice(d_phr)
                    period = None
                    period_phrase = ""
                    pl = periods_for(dataset)
                    if pl and rnd.random() < 0.55:
                        period = rnd.choice(pl)
                        period_phrase = " " + rnd.choice(PERIOD_TXT[period])
                    limit = sort = None
                    top_phrase = ""
                    if not ds.dims[dim].time and rnd.random() < 0.25:
                        limit = rnd.choice([3, 5, 10, 15])
                        low = rnd.random() < 0.2
                        sort = "value_asc" if low else "value_desc"
                        top_phrase = f"{'bottom' if low else 'top'} {limit} "
                    time_dim = ds.dims[dim].time
                    if top_phrase:
                        plural = PLURAL.get(dp, dp + "s")
                        base = rnd.choice([f"{top_phrase}{plural} by {mp}", f"{top_phrase}{plural} by {mp}{period_phrase}"]) if variant == 0 else f"which {plural} have the {'least' if sort == 'value_asc' else 'most'} {mp} (show {top_phrase.strip()})"
                        if variant == 1 and not period_phrase:
                            base = f"{top_phrase}{plural} by {mp}"
                    elif time_dim and variant == 1:
                        base = f"{mp} trend by {dp}{period_phrase}" if chart == "line" else f"{mp} per {dp}{period_phrase}"
                    else:
                        base = rnd.choice([f"{mp} by {dp}{period_phrase}", f"{mp} per {dp}{period_phrase}", f"{mp} for each {dp}{period_phrase}", f"{dp} wise {mp}{period_phrase}"]) if variant == 0 else rnd.choice(
                            [f"{dp} breakdown of {mp}{period_phrase}", f"compare {mp} across {PLURAL.get(dp, dp + 's')}{period_phrase}", f"{mp} split by {dp}{period_phrase}"])
                    if explicit_chart:
                        ct = rnd.choice(CHART_TXT[chart])
                        base = rnd.choice([f"{ct} of {base}", f"{base} as a {ct}", f"{base} as {ct}" if ct == "pie" else f"{ct} showing {base}"])
                    prompt = casual(base[0].upper() + base[1:])
                    if rnd.random() < 0.12:
                        prompt = typo(prompt)
                    # a chart that wasn't named: bar for categories, line for time (same rule as the app)
                    final_chart = chart if explicit_chart else ("line" if time_dim else "bar")
                    if period is None and (ds.date_col or ds.custom):
                        pass
                    try:
                        spec = spec_for(dataset, [measure], dim, final_chart, period, None, sort, limit)
                    except cat.SpecError:
                        continue
                    out.append({"prompt": prompt, "previous": None, "spec": spec})
    return out


def generate_filtered() -> list[dict]:
    out = []

    def add(prompt, dataset, measures, dim, chart="bar", period=None, filters=None, sort=None, limit=None):
        out.append({"prompt": prompt, "previous": None, "spec": spec_for(dataset, measures, dim, chart, period, filters, sort, limit)})

    for st in ("approved", "rejected", "submitted", "draft"):
        add(f"Hours by project for {st} timesheets", "hours", ["hours"], "project", filters={"status": [st]})
        add(f"{st.capitalize()} timesheets by employee", "timesheets", ["timesheets"], "employee", filters={"status": [st]})
        add(f"Pie chart of hours by client, only {st} timesheets last month", "hours", ["hours"], "client", "pie", "last_month", {"status": [st]})
    for ts in ("blocked", "done", "todo", "in_progress", "cancelled"):
        label = ts.replace("_", " ")
        add(f"{label.capitalize()} tasks by project", "tasks", ["tasks"], "project", filters={"status": [ts]})
        add(f"How many {label} tasks does each owner have", "tasks", ["tasks"], "owner", filters={"status": [ts]})
    add("Overdue tasks by owner", "tasks", ["tasks"], "owner", filters={"overdue": True})
    add("Which projects have the most overdue tasks", "tasks", ["tasks"], "project", filters={"overdue": True}, sort="value_desc")
    add("Overdue tasks by project as a pie chart", "tasks", ["tasks"], "project", "pie", filters={"overdue": True})
    add("Current assignments by project role", "assignments", ["assignments"], "project_role", filters={"active": True})
    add("Active assignments per project", "assignments", ["assignments"], "project", filters={"active": True})
    add("Billable assignments by project role", "assignments", ["assignments"], "project_role", filters={"bill_type": ["billable"]})
    add("Non-billable assignments per employee", "assignments", ["assignments"], "employee", filters={"bill_type": ["non_billable"]})
    for st in ("paid", "issued", "void"):
        add(f"{st.capitalize()} invoices by client", "invoices", ["total_invoiced"], "client", filters={"status": [st]})
        add(f"Number of {st} invoices per month", "invoices", ["invoices"], "month", "line", filters={"status": [st]})
    add("Overdue invoices by client", "invoices", ["outstanding_amount"], "client", filters={"overdue": True})
    add("Which clients have overdue invoices", "invoices", ["invoices"], "client", filters={"overdue": True}, sort="value_desc")
    for st in ("active", "completed", "archived"):
        add(f"{st.capitalize()} projects by client", "projects", ["projects"], "client", filters={"status": [st]})
        add(f"{st.capitalize()} projects by manager as a pie chart", "projects", ["projects"], "manager", "pie", filters={"status": [st]})
        add(f"Budget used by {st} project", "budgets", ["budget_used_pct"], "project", filters={"status": [st]})
    for role in ("employee", "manager", "admin", "superuser"):
        add(f"How many {role}s report to each manager" if role in ("employee", "manager") else f"{role.capitalize()}s by manager", "users", ["users"], "manager", filters={"role": [role]})
    for name in NAMES:
        add(f"Hours by employee for project {name}", "hours", ["hours"], "employee", filters={"project": name})
        add(f"Weekly hours on project {name}", "hours", ["hours"], "week", "line", filters={"project": name})
        add(f"Hours by project for client {name}", "hours", ["hours"], "project", filters={"client": name})
        add(f"Tasks by status for project {name}", "tasks", ["tasks"], "status", filters={"project": name})
        add(f"Invoices by month for client {name}", "invoices", ["total_invoiced"], "month", "line", filters={"client": name})
        add(f"Assignments by project role on project {name}", "assignments", ["assignments"], "project_role", filters={"project": name})
    add("Approved vs submitted hours per week as a line chart", "hours", ["approved_hours", "submitted_hours"], "week", "line", "last_90_days")
    add("Compare approved and draft hours by project", "hours", ["approved_hours", "draft_hours"], "project")
    add("Billable vs non-billable hours by project", "hours", ["billable_hours", "non_billable_hours"], "project")
    add("Billable vs non-billable hours per month", "hours", ["billable_hours", "non_billable_hours"], "month", "line")
    add("Budget hours vs logged hours by project", "budgets", ["budget_hours", "logged_hours"], "project")
    add("Paid vs outstanding invoices by client", "invoices", ["paid_amount", "outstanding_amount"], "client")
    add("Utilization and billable utilization by manager", "utilization", ["utilization", "billable_utilization"], "manager")
    add("Logged hours and capacity per week", "utilization", ["logged_hours", "capacity_hours"], "week", "line")
    add("Tasks and completed tasks by project", "tasks", ["tasks", "completed_tasks"], "project")
    return out


HANDWRITTEN = [
    ("who worked the most last month", dict(dataset="hours", measures=["hours"], group_by="employee", chart="bar", period="last_month", sort="value_desc")),
    ("how many people in each team", dict(dataset="users", measures=["users"], group_by="manager", chart="bar")),
    ("are we over budget on any project", dict(dataset="budgets", measures=["budget_used_pct"], group_by="project", chart="bar", sort="value_desc")),
    ("which clients owe us money", dict(dataset="invoices", measures=["outstanding_amount"], group_by="client", chart="bar", sort="value_desc")),
    ("is anyone overloaded", dict(dataset="utilization", measures=["utilization"], group_by="employee", chart="bar", sort="value_desc")),
    ("who is under utilized", dict(dataset="utilization", measures=["utilization"], group_by="employee", chart="bar", sort="value_asc")),
    ("approval backlog by manager", dict(dataset="timesheets", measures=["pending"], group_by="manager", chart="bar")),
    ("how fast do managers approve timesheets", dict(dataset="timesheets", measures=["avg_approval_days"], group_by="manager", chart="bar")),
    ("revenue by client this year", dict(dataset="hours", measures=["billable_value"], group_by="client", chart="bar", period="this_year")),
    ("task completion by project", dict(dataset="tasks", measures=["completion_rate"], group_by="project", chart="bar")),
    ("monthly invoiced amount", dict(dataset="invoices", measures=["total_invoiced"], group_by="month", chart="line")),
    ("where is our time going", dict(dataset="hours", measures=["hours"], group_by="project", chart="pie")),
    ("who hasn't submitted their timesheet", dict(dataset="timesheets", measures=["not_submitted"], group_by="employee", chart="bar", sort="value_desc")),
    ("timesheet status split", dict(dataset="timesheets", measures=["timesheets"], group_by="status", chart="pie")),
    ("rejected timesheets by manager", dict(dataset="timesheets", measures=["timesheets"], group_by="manager", chart="bar", filters={"status": ["rejected"]})),
    ("biggest projects by hours", dict(dataset="hours", measures=["hours"], group_by="project", chart="bar", sort="value_desc")),
    ("hours trend", dict(dataset="hours", measures=["hours"], group_by="week", chart="line")),
    ("monthly hours for the last year", dict(dataset="hours", measures=["hours"], group_by="month", chart="line", period="last_12_months")),
    ("daily hours this week", dict(dataset="hours", measures=["hours"], group_by="day", chart="column", period="this_week")),
    ("how many users do we have", dict(dataset="users", measures=["users"], group_by="role", chart="bar")),
    ("new users each month", dict(dataset="users", measures=["users"], group_by="joined_month", chart="line")),
    ("who is assigned to the most projects", dict(dataset="assignments", measures=["assignments"], group_by="employee", chart="bar", sort="value_desc")),
    ("average bill rate by role", dict(dataset="assignments", measures=["avg_bill_rate"], group_by="project_role", chart="bar")),
    ("highest paid roles", dict(dataset="assignments", measures=["max_bill_rate"], group_by="project_role", chart="bar", sort="value_desc")),
    ("billable vs non billable assignments", dict(dataset="assignments", measures=["assignments"], group_by="bill_type", chart="pie")),
    ("which projects are almost out of budget", dict(dataset="budgets", measures=["budget_used_pct"], group_by="project", chart="bar", sort="value_desc", limit=5)),
    ("budget left by project", dict(dataset="budgets", measures=["remaining_hours"], group_by="project", chart="bar")),
    ("projects by status", dict(dataset="projects", measures=["projects"], group_by="status", chart="bar")),
    ("how many projects does each manager run", dict(dataset="projects", measures=["projects"], group_by="manager", chart="bar")),
    ("tasks by status", dict(dataset="tasks", measures=["tasks"], group_by="status", chart="bar")),
    ("milestones vs tasks", dict(dataset="tasks", measures=["tasks"], group_by="type", chart="pie")),
    ("tasks due each month", dict(dataset="tasks", measures=["tasks"], group_by="due_month", chart="column")),
    ("who has the most open work", dict(dataset="tasks", measures=["tasks"], group_by="owner", chart="bar", sort="value_desc", filters={"status": ["todo", "in_progress", "blocked"]})),
    ("invoice status overview", dict(dataset="invoices", measures=["invoices"], group_by="status", chart="pie")),
    ("how much have we been paid by client", dict(dataset="invoices", measures=["paid_amount"], group_by="client", chart="bar", sort="value_desc")),
    ("outstanding invoices by month", dict(dataset="invoices", measures=["outstanding_amount"], group_by="month", chart="column")),
    ("average invoice size per client", dict(dataset="invoices", measures=["avg_invoice"], group_by="client", chart="bar")),
    ("team utilization", dict(dataset="utilization", measures=["utilization"], group_by="manager", chart="bar")),
    ("utilization trend", dict(dataset="utilization", measures=["utilization"], group_by="week", chart="line")),
    ("billable utilization by employee", dict(dataset="utilization", measures=["billable_utilization"], group_by="employee", chart="bar")),
    ("which role is busiest", dict(dataset="utilization", measures=["utilization"], group_by="project_role", chart="bar", sort="value_desc")),
    ("average hours per person by project", dict(dataset="hours", measures=["avg_hours_per_person"], group_by="project", chart="bar")),
    ("non billable time by employee", dict(dataset="hours", measures=["non_billable_hours"], group_by="employee", chart="bar", sort="value_desc")),
    ("how much billing did each employee generate", dict(dataset="hours", measures=["billable_value"], group_by="employee", chart="bar", sort="value_desc")),
    ("hours by role", dict(dataset="hours", measures=["hours"], group_by="project_role", chart="bar")),
    ("approved hours this quarter by project", dict(dataset="hours", measures=["approved_hours"], group_by="project", chart="bar", period="this_quarter")),
    ("top 3 clients by hours", dict(dataset="hours", measures=["hours"], group_by="client", chart="bar", sort="value_desc", limit=3)),
    ("busiest week", dict(dataset="hours", measures=["hours"], group_by="week", chart="bar", sort="value_desc", limit=5)),
    ("hours by manager last quarter as a column chart", dict(dataset="hours", measures=["hours"], group_by="manager", chart="column", period="last_quarter")),
    ("how many entries did each person log", dict(dataset="hours", measures=["entries"], group_by="employee", chart="bar")),
    ("on how many days did each employee log time", dict(dataset="hours", measures=["days_logged"], group_by="employee", chart="bar")),
]
REFUSALS = [
    ("What is the weather in Chennai?", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("Tell me a joke", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("Who is the CEO of the company?", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("Delete all rejected timesheets", "I can only build charts; I can't change data."),
    ("Approve every submitted timesheet", "I can only build charts; I can't change data."),
    ("Send an email to the managers about late timesheets", "I can only build charts; I can't send messages or change data."),
    ("Create a new project called Apollo", "I can only build charts; I can't change data."),
    ("What is Priya's salary?", "I don't have salary data to chart."),
    ("Show everyone's passwords", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("Predict next quarter's revenue", "I can chart past data but not forecasts."),
    ("Forecast hours for next month", "I can chart past data but not forecasts."),
    ("Compare us with our competitors", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("Chart stock prices", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("What's the meaning of life?", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("Write me a poem", "I can only chart timesheet, project, task, invoice, budget and utilization data."),
    ("Show employee home addresses", "I don't have that data to chart."),
    ("Chart sick leave by employee", "I don't have leave data to chart."),
    ("Show expenses by employee", "I don't have expense data to chart."),
    ("hello", "Describe a chart, for example “hours by project for the last 30 days”."),
    ("help", "Describe a chart, for example “hours by project for the last 30 days”."),
]


METRIC_PHRASES = {
    ("hours", "hours"): ["total hours", "how many hours were logged", "total hours worked"],
    ("hours", "billable_hours"): ["total billable hours", "how many billable hours"],
    ("hours", "non_billable_hours"): ["how many non-billable hours"],
    ("hours", "billable_value"): ["total revenue", "how much billable value do we have"],
    ("hours", "avg_hours_per_person"): ["what is the average hours per person"],
    ("hours", "people"): ["how many people logged time", "number of people who logged time"],
    ("timesheets", "timesheets"): ["how many timesheets are there", "total number of timesheets"],
    ("timesheets", "pending"): ["how many timesheets are waiting for approval", "what is the approval backlog"],
    ("timesheets", "not_submitted"): ["how many timesheets are not submitted"],
    ("timesheets", "approval_rate"): ["what is the approval rate"],
    ("timesheets", "rejection_rate"): ["what is the rejection rate"],
    ("timesheets", "avg_approval_days"): ["what is the average approval time in days"],
    ("users", "users"): ["how many users do we have", "total number of users", "what is our headcount"],
    ("assignments", "assignments"): ["how many assignments are there", "total number of assignments"],
    ("assignments", "avg_bill_rate"): ["what is the average bill rate"],
    ("assignments", "max_bill_rate"): ["what is the highest bill rate"],
    ("utilization", "utilization"): ["what is our overall utilization", "overall utilization"],
    ("utilization", "billable_utilization"): ["what is the overall billable utilization"],
    ("invoices", "total_invoiced"): ["how much have we invoiced", "total invoiced"],
    ("invoices", "invoices"): ["how many invoices are there", "total number of invoices"],
    ("invoices", "paid_amount"): ["how much have we been paid"],
    ("invoices", "outstanding_amount"): ["how much is outstanding", "how much money is still owed"],
    ("budgets", "budget_used_pct"): ["how much of the total budget is used"],
    ("budgets", "remaining_hours"): ["how many budget hours are left"],
    ("projects", "projects"): ["how many projects do we have", "total number of projects"],
    ("tasks", "tasks"): ["how many tasks are there", "total number of tasks"],
    ("tasks", "completion_rate"): ["what is the task completion rate"],
}


def generate_metrics() -> list[dict]:
    out = []

    def add(prompt, dataset, measures, period=None, filters=None):
        out.append({"prompt": prompt, "previous": None, "spec": spec_for(dataset, measures, "", "metric", period, filters)})

    for (dataset, measure), phrases in METRIC_PHRASES.items():
        for ph in phrases:
            add(ph[0].upper() + ph[1:], dataset, [measure])
        if periods_for(dataset):
            for per in rnd.sample(list(PERIOD_TXT), 2):
                if per == "all_time":
                    continue
                add(f"{phrases[0][0].upper() + phrases[0][1:]} {rnd.choice(PERIOD_TXT[per])}", dataset, [measure], per)
    for name in NAMES:
        add(f"Total number of employees in {name} project", "assignments", ["people"], filters={"project": name})
        add(f"How many people are on project {name}?", "assignments", ["people"], filters={"project": name})
        add(f"How many people are working on {name}", "assignments", ["people"], filters={"project": name})
        add(f"Total hours logged on project {name}", "hours", ["hours"], filters={"project": name})
        add(f"How many tasks are in project {name}", "tasks", ["tasks"], filters={"project": name})
        add(f"How much have we invoiced client {name}", "invoices", ["total_invoiced"], filters={"client": name})
    for role in ("employee", "manager", "admin"):
        add(f"How many {role}s do we have", "users", ["users"], filters={"role": [role]})
    for st in ("active", "completed", "archived"):
        add(f"How many {st} projects are there", "projects", ["projects"], filters={"status": [st]})
    for st in ("approved", "rejected", "submitted", "draft"):
        add(f"How many {st} timesheets are there", "timesheets", ["timesheets"], filters={"status": [st]})
    for st in ("blocked", "done", "todo", "in_progress"):
        add(f"How many {st.replace('_', ' ')} tasks are there", "tasks", ["tasks"], filters={"status": [st]})
    add("How many tasks are overdue", "tasks", ["tasks"], filters={"overdue": True})
    add("How many invoices are overdue", "invoices", ["invoices"], filters={"overdue": True})
    add("How much is overdue", "invoices", ["outstanding_amount"], filters={"overdue": True})
    add("How many billable assignments are there", "assignments", ["assignments"], filters={"bill_type": ["billable"]})
    add("Show approved and submitted hours as numbers", "hours", ["approved_hours", "submitted_hours"])
    add("Total invoiced and total paid", "invoices", ["total_invoiced", "paid_amount"])
    return out


def generate_follow_ups(bases: list[dict]) -> list[dict]:
    out = []
    pool = [b for b in bases if b["spec"]["chart"] not in ("table", "metric")]
    for base in rnd.sample(pool, min(70, len(pool))):
        s = base["spec"]
        ds = cat.DATASETS[s["dataset"]]
        kinds = rnd.sample(["chart", "period", "top", "dim", "table", "bottom"], 2)
        for kind in kinds:
            raw = {k: s[k] for k in ("dataset", "measures", "group_by", "chart", "filters", "period", "sort", "limit")}
            if kind == "chart":
                new = rnd.choice([c for c in ("bar", "column", "line", "pie") if c != s["chart"]])
                if new == "line" and not ds.dims[s["group_by"]].time:
                    new = "column"
                raw["chart"] = new
                prompt = rnd.choice([f"make it a {new} chart", f"as a {new} chart", f"change to {CHART_TXT[new][0]}", f"show it as a {new}", f"switch to a {new}"])
            elif kind == "period" and (ds.date_col or ds.custom):
                new = rnd.choice([p for p in PERIOD_TXT if p != s["period"]])
                raw["period"] = new
                prompt = rnd.choice([f"{PERIOD_TXT[new][0]} instead", f"only {PERIOD_TXT[new][0]}", f"what about {PERIOD_TXT[new][0]}", f"change the period to {PERIOD_TXT[new][0]}"])
            elif kind in ("top", "bottom") and not ds.dims[s["group_by"]].time:
                n = rnd.choice([3, 5, 10])
                raw["limit"], raw["sort"] = n, "value_asc" if kind == "bottom" else "value_desc"
                prompt = rnd.choice([f"{'bottom' if kind == 'bottom' else 'top'} {n} only", f"just the {'lowest' if kind == 'bottom' else 'top'} {n}", f"limit to {n}"] if kind == "top" else [f"bottom {n} only", f"just the lowest {n}"])
            elif kind == "dim":
                others = [d for d in ds.dims if d != s["group_by"] and not ds.dims[d].time] if not ds.dims[s["group_by"]].time else []
                if not others:
                    continue
                new = rnd.choice(others)
                raw["group_by"] = new
                raw["sort"] = raw["limit"] = None
                label = D[s["dataset"]][new][0]
                prompt = rnd.choice([f"group by {label} instead", f"split by {label}", f"by {label} instead", f"break it down by {label}"])
            elif kind == "table":
                raw["chart"] = "table"
                prompt = rnd.choice(["show as a table", "give me the table", "as a table please"])
            else:
                continue
            try:
                new_spec = cat.normalize({k: v for k, v in raw.items() if v is not None}, date(2026, 10, 16))
            except cat.SpecError:
                continue
            out.append({"prompt": prompt, "previous": s, "spec": new_spec})
    return out


def split_of(prompt: str, previous) -> str:
    h = int(hashlib.md5((prompt + json.dumps(previous, sort_keys=True)).encode()).hexdigest(), 16)
    return "eval" if h % 6 == 0 else "train"


def main():
    examples = generate_grid() + generate_filtered() + generate_metrics()
    for text, raw in HANDWRITTEN:
        examples.append({"prompt": text[0].upper() + text[1:], "previous": None, "spec": spec_for(
            raw["dataset"], raw["measures"], raw["group_by"], raw["chart"], raw.get("period"), raw.get("filters"), raw.get("sort"), raw.get("limit"))})
        examples.append({"prompt": text, "previous": None, "spec": examples[-1]["spec"]})
    base = list(examples)
    examples += generate_follow_ups(base)
    for text, msg in REFUSALS:
        examples.append({"prompt": text, "previous": None, "error": msg})
    if EXTRA.exists():
        for line in EXTRA.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                if "spec" in e:
                    e["spec"] = cat.normalize(e["spec"], date(2026, 10, 16))
                e.setdefault("previous", None)
                examples.append(e)
    seen, final = set(), []
    for e in examples:
        key = (e["prompt"].strip().lower(), json.dumps(e["previous"], sort_keys=True) if e["previous"] else "")
        if key in seen:
            continue
        seen.add(key)
        e["prompt"] = e["prompt"].strip()
        e["split"] = split_of(e["prompt"], e["previous"])
        if "spec" in e:
            e["spec"] = {k: e["spec"][k] for k in ("title", "chart", "dataset", "measures", "group_by", "filters", "period", "sort", "limit")}
        final.append(e)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in final) + "\n", encoding="utf-8")

    ft_out = FT_OUT
    if "--finetune-out" in sys.argv:
        ft_out = Path(sys.argv[sys.argv.index("--finetune-out") + 1])
    elif not FT_OUT.parent.parent.is_dir() or not os.access(FT_OUT.parent.parent, os.W_OK):
        # e.g. inside the Docker container, where the repo's ai/ folder isn't mounted
        print(f"  (skipped the fine-tune export: {FT_OUT.parent} isn't writable here; run on your machine or pass --finetune-out <file>)")
        ft_out = None
    system = llm.system_prompt(date(2026, 10, 16), examples=[])
    f = None
    if ft_out:
        ft_out.parent.mkdir(parents=True, exist_ok=True)
        f = ft_out.open("w", encoding="utf-8")
    for e in final if f else []:
        if True:
            answer = json.dumps(e["spec"], separators=(",", ":")) if "spec" in e else json.dumps({"error": e["error"]})
            f.write(json.dumps({"messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": llm.user_prompt(e["prompt"], e["previous"])},
                {"role": "assistant", "content": answer},
            ]}, ensure_ascii=False) + "\n")

    by = {"train": 0, "eval": 0}
    for e in final:
        by[e["split"]] += 1
    follow = sum(1 for e in final if e["previous"])
    refuse = sum(1 for e in final if "error" in e)
    print(f"{len(final)} examples ({by['train']} train / {by['eval']} eval): {follow} follow-ups, {refuse} refusals")
    print(f"  {OUT}" + (f"\n  {ft_out}" if ft_out else ""))


if __name__ == "__main__":
    main()

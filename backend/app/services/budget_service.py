"""
Budget vs actual for a project.

A project can carry an hours budget, a money budget, or both. They're compared with:
  * logged   - hours on approved timesheets plus those waiting for approval (drafts aren't counted),
               valued at the bill rate of the assignment covering each day (billable codes only)
  * billed   - what billing runs that are ready for / sent to invoicing contain
Health: "over" past 100% of a budget, "warning" from the project's alert % (default 80), else "on_track".
Visible to admins and the project's manager.
"""
from datetime import date, timedelta
from typing import Optional

from app.db.database import Database
from app.dependencies import is_admin
from app.services import org_scope
from app.gateway.errors import ForbiddenError, NotFoundError
from app.models.budget import BudgetIn, BudgetOut, BudgetSummaryRow, TaskBudgetRow, WeekPoint
from app.repositories import billing_repo, budget_repo, project_repo, task_repo


def _f(v) -> float:
    return float(v or 0)


def _r2(v: float) -> float:
    return round(v + 1e-9, 2)


def _day(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _project_for(db: Database, user: dict, project_id: str) -> dict:
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(user, project)
    if not is_admin(user) and project.get("manager_id") != user["id"]:
        raise ForbiddenError("Only the project's manager can see its budget.")
    return project


def _pct(used: float, budget: Optional[float]) -> Optional[float]:
    return round(used / budget * 100, 1) if budget else None


def _health(pcts: list[Optional[float]], alert: float) -> str:
    known = [p for p in pcts if p is not None]
    if not known:
        return "none"
    worst = max(known)
    return "over" if worst > 100 else "warning" if worst >= alert else "on_track"


def _actuals(db: Database, project_id: str) -> dict:
    """Walk every logged hour once: split by status, task and week, and value it at the covering rate."""
    assignments: dict[str, list[dict]] = {}
    for a in billing_repo.project_assignments(db, project_id):
        assignments.setdefault(a["user_id"], []).append(a)

    out = {"approved": 0.0, "pending": 0.0, "draft": 0.0, "amount": 0.0, "non_billable": 0.0, "unrated": 0.0,
           "by_task": {}, "by_week": {}}
    for e in budget_repo.entries_for_project(db, project_id):
        hours = _f(e["hours"])
        if e["status"] == "approved":
            out["approved"] += hours
        elif e["status"] == "submitted":
            out["pending"] += hours
        else:  # draft / rejected: still being worked on, not counted yet
            out["draft"] += hours
            continue
        day = _day(e["entry_date"])
        covering = [a for a in assignments.get(e["user_id"], []) if _day(a["start_date"]) <= day <= _day(a["end_date"])]
        amount = 0.0
        if not covering:
            out["unrated"] += hours
        else:
            a = max(covering, key=lambda x: str(x["start_date"]))
            if a["bill_type"] == "non_billable":
                out["non_billable"] += hours
            else:
                amount = hours * _f(a["bill_rate"])
        out["amount"] += amount
        out["by_task"][e["task_id"]] = out["by_task"].get(e["task_id"], 0.0) + hours
        week = day - timedelta(days=day.weekday())
        h, m = out["by_week"].get(week, (0.0, 0.0))
        out["by_week"][week] = (h + hours, m + amount)
    return out


def _build(db: Database, project: dict, *, detail: bool) -> BudgetOut:
    pid = project["id"]
    settings = billing_repo.get_settings(db, pid)
    budget = budget_repo.get(db, pid) or {}
    b_hours = _f(budget.get("budget_hours")) or None
    b_amount = _f(budget.get("budget_amount")) or None
    alert = _f(budget.get("alert_pct")) or 80.0

    a = _actuals(db, pid)
    logged_hours = a["approved"] + a["pending"]
    logged_amount = a["amount"]
    billed_amount = billing_repo.billed_to_date(db, pid)

    hours_pct, amount_pct = _pct(logged_hours, b_hours), _pct(logged_amount, b_amount)
    out = BudgetOut(
        project_id=pid, project_name=project["name"], client_name=project.get("client_name"), status=project["status"],
        manager_name=project.get("manager_name"), currency=settings.get("currency") or "INR",
        billing_model=settings.get("billing_model") or "time_material",
        contract_value=None if settings.get("fixed_price") is None else _f(settings["fixed_price"]),
        budget_hours=b_hours, budget_amount=b_amount, alert_pct=alert,
        approved_hours=_r2(a["approved"]), pending_hours=_r2(a["pending"]), draft_hours=_r2(a["draft"]),
        logged_hours=_r2(logged_hours), logged_amount=_r2(logged_amount),
        non_billable_hours=_r2(a["non_billable"]), unrated_hours=_r2(a["unrated"]),
        billed_hours=_r2(budget_repo.billed_hours(db, pid)), billed_amount=_r2(billed_amount),
        hours_used_pct=hours_pct, amount_used_pct=amount_pct, billed_pct=_pct(billed_amount, b_amount),
        remaining_hours=None if b_hours is None else _r2(b_hours - logged_hours),
        remaining_amount=None if b_amount is None else _r2(b_amount - logged_amount),
        health=_health([hours_pct, amount_pct], alert),
    )
    if not detail:
        return out

    rows: list[TaskBudgetRow] = []
    for t in task_repo.list_for_project(db, pid):
        logged = _r2(a["by_task"].get(t["id"], 0.0))
        est = None if t.get("estimated_hours") is None else _f(t["estimated_hours"])
        rows.append(TaskBudgetRow(
            task_id=t["id"], name=t["name"], is_milestone=bool(t.get("is_milestone")), status=t["status"],
            owner_name=t.get("owner_name"), due_date=_day(t["due_date"]) if t.get("due_date") else None,
            estimated_hours=est, logged_hours=logged, used_pct=_pct(logged, est), over_estimate=bool(est and logged > est),
        ))
    untasked = a["by_task"].get(None, 0.0)
    if untasked > 0:
        rows.append(TaskBudgetRow(name="No task selected", logged_hours=_r2(untasked)))
    out.tasks = rows

    cum_h = cum_m = 0.0
    for week in sorted(a["by_week"]):
        h, m = a["by_week"][week]
        cum_h, cum_m = cum_h + h, cum_m + m
        out.weeks.append(WeekPoint(week_start=week, hours=_r2(h), cumulative_hours=_r2(cum_h), amount=_r2(m), cumulative_amount=_r2(cum_m)))
    return out


# ---- public ---------------------------------------------------------------------

def get_project(db: Database, user: dict, project_id: str) -> BudgetOut:
    return _build(db, _project_for(db, user, project_id), detail=True)


def save_budget(db: Database, user: dict, project_id: str, payload: BudgetIn) -> BudgetOut:
    project = _project_for(db, user, project_id)
    hours = payload.budget_hours or None
    amount = payload.budget_amount or None
    if hours is None and amount is None:
        budget_repo.delete(db, project_id)  # nothing left to compare with
    else:
        budget_repo.save(db, project_id, hours, amount, payload.alert_pct)
    db.commit()
    return _build(db, project, detail=True)


def summary(db: Database, user: dict, *, include_archived: bool = False) -> list[BudgetSummaryRow]:
    rows = billing_repo.list_projects(db, manager_id=None if is_admin(user) else user["id"], organization_id=org_scope.scope_of(user))
    out: list[BudgetSummaryRow] = []
    for r in rows:
        if r["status"] == "archived" and not include_archived:
            continue
        project = project_repo.get_by_id(db, r["project_id"])
        b = _build(db, project, detail=False)
        out.append(BudgetSummaryRow(
            project_id=b.project_id, project_name=b.project_name, client_name=b.client_name, status=b.status,
            manager_name=b.manager_name, currency=b.currency, budget_hours=b.budget_hours, budget_amount=b.budget_amount,
            logged_hours=b.logged_hours, logged_amount=b.logged_amount, billed_amount=b.billed_amount,
            hours_used_pct=b.hours_used_pct, amount_used_pct=b.amount_used_pct, health=b.health,
        ))
    order = {"over": 0, "warning": 1, "on_track": 2, "none": 3}
    out.sort(key=lambda x: (order[x.health], x.project_name.lower()))
    return out

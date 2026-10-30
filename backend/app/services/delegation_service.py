"""Approval delegation.

A manager can hand their timesheet approvals, for a period of time, to
  * a person (identified by email) - who then sees and approves that
    manager's direct reports' timesheets, or
  * the AI agent - which approves submitted timesheets that pass a fixed set of
    checks and leaves the rest pending for a human (see `ai_review`).
The delegation only ever applies between its start and end dates and can be
revoked at any time.
"""
import json
from datetime import date
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.delegation import AiHeld, AiRules, AiRunOut, DelegationCreate, DelegationOut
from app.repositories import assignment_repo, delegation_repo, timesheet_repo, user_repo
from app.services import notification_service

# The AI agent's rules (no LLM involved - deterministic, so every decision is explainable).
# Each AI delegation carries its own `AiRules`; these are the defaults.


def _d(value) -> date:
    return date.fromisoformat(str(value)[:10])


def _status(row: dict, today: date) -> str:
    if row["revoked_at"]:
        return "revoked"
    if _d(row["end_date"]) < today:
        return "expired"
    if _d(row["start_date"]) > today:
        return "upcoming"
    return "active"


def rules_of(row: dict) -> AiRules:
    """The rules stored on an AI delegation (defaults when none were saved)."""
    raw = row.get("ai_rules")
    if raw:
        try:
            return AiRules(**json.loads(raw))
        except (ValueError, TypeError):
            pass
    return AiRules()


def _out(row: dict, today: date) -> DelegationOut:
    return DelegationOut(
        id=row["id"],
        manager_id=row["manager_id"],
        manager_name=row["manager_name"],
        mode=row["mode"],
        delegate_id=row["delegate_id"],
        delegate_name=row["delegate_name"],
        delegate_email=row["delegate_email"],
        start_date=_d(row["start_date"]),
        end_date=_d(row["end_date"]),
        ai_rules=rules_of(row) if row["mode"] == "ai" else None,
        status=_status(row, today),
        created_at=row["created_at"],
    )


def create(db: Database, manager: dict, payload: DelegationCreate) -> DelegationOut:
    today = date.today()
    if payload.end_date < payload.start_date:
        raise ConflictError("The end date can't be before the start date.")
    if payload.end_date < today:
        raise ConflictError("The delegation period has already ended.")

    delegate_id = None
    if payload.mode == "person":
        email = (payload.delegate_email or "").strip()
        if not email:
            raise ConflictError("Enter the email of the person you want to delegate to.")
        delegate = user_repo.get_by_email_ci(db, email)
        if not delegate:
            raise NotFoundError("No user found with that email.")
        if delegate["id"] == manager["id"]:
            raise ConflictError("You can't delegate to yourself.")
        if delegate["role"] not in ("manager", "admin"):
            raise ConflictError("That person is not a manager, so they can't approve timesheets.")
        delegate_id = delegate["id"]

    if delegation_repo.has_overlap(db, manager["id"], payload.mode, delegate_id, payload.start_date, payload.end_date):
        raise ConflictError("You already have a delegation like this for an overlapping period.")

    rules_json = None
    if payload.mode == "ai":
        rules = payload.ai_rules or AiRules()
        if rules.max_day_hours and rules.max_week_hours and rules.max_day_hours > rules.max_week_hours:
            raise ConflictError("The daily limit can't be higher than the weekly limit.")
        rules_json = rules.model_dump_json()

    row = delegation_repo.create(
        db, manager_id=manager["id"], mode=payload.mode, delegate_id=delegate_id,
        start=payload.start_date, end=payload.end_date, ai_rules=rules_json,
    )
    if delegate_id:
        notification_service.notify(
            db, "approval_delegated", delegate_id,
            f"{manager['full_name']} delegated timesheet approvals to you from {payload.start_date} to {payload.end_date}.",
        )
    return _out(row, today)


def list_given(db: Database, manager: dict) -> list[DelegationOut]:
    today = date.today()
    return [_out(r, today) for r in delegation_repo.list_given(db, manager["id"])]


def list_received(db: Database, user: dict) -> list[DelegationOut]:
    today = date.today()
    return [_out(r, today) for r in delegation_repo.list_received(db, user["id"])]


def revoke(db: Database, manager: dict, delegation_id: str) -> None:
    row = delegation_repo.get_by_id(db, delegation_id)
    if not row:
        raise NotFoundError("Delegation not found.")
    if row["manager_id"] != manager["id"]:
        raise ForbiddenError("You can only revoke your own delegations.")
    delegation_repo.revoke(db, delegation_id)


def active_delegators(db: Database, user_id: str) -> dict[str, str]:
    """{manager_id: manager_name} for every manager who has an in-force person
    delegation to this user."""
    rows = delegation_repo.list_active(db, date.today(), delegate_id=user_id, mode="person")
    return {r["manager_id"]: r["manager_name"] for r in rows}


# ---- AI agent -------------------------------------------------------------------

def ai_review(db: Database, timesheet: dict, rules: AiRules) -> list[str]:
    """Why the AI agent would NOT approve this timesheet under `rules` (empty = approve)."""
    reasons: list[str] = []
    entries = timesheet_repo.list_entries(db, timesheet["id"])
    total = sum(float(e["hours"]) for e in entries)
    if rules.require_hours and total <= 0:
        reasons.append("no hours logged")
    if rules.max_week_hours and total > rules.max_week_hours:
        reasons.append(f"{total:g}h in the week (limit {rules.max_week_hours:g}h)")
    per_day: dict[str, float] = {}
    for e in entries:
        day = str(e["entry_date"])[:10]
        per_day[day] = per_day.get(day, 0) + float(e["hours"])
        if (
            rules.within_assignment
            and float(e["hours"]) > 0
            and not assignment_repo.covering(db, e["project_id"], timesheet["user_id"], _d(day))
        ):
            reasons.append(f"hours on {e['project_name']} on {day} fall outside the employee's assignment")
    if rules.max_day_hours:
        for day, hrs in sorted(per_day.items()):
            if hrs > rules.max_day_hours:
                reasons.append(f"{hrs:g}h on {day} (limit {rules.max_day_hours:g}h a day)")
    # Keep the list short and free of repeats.
    return list(dict.fromkeys(reasons))[:5]


def _active_ai_rules(db: Database, manager_id: str) -> Optional[AiRules]:
    """The rules of the AI delegation in force today for this manager (None = AI isn't switched on)."""
    rows = delegation_repo.list_active(db, date.today(), manager_id=manager_id, mode="ai")
    return rules_of(rows[0]) if rows else None


def _auto_approve(db: Database, manager_id: str, timesheet: dict) -> dict:
    updated = timesheet_repo.approve(
        db, timesheet["id"], manager_id, "Approved automatically by the AI agent (approval delegated by the manager)."
    )
    notification_service.notify(
        db, "ai_auto_approved", timesheet["user_id"],
        f"Your timesheet for the week of {str(timesheet['week_start_date'])[:10]} was approved by the AI agent.",
    )
    return updated


def sweep_for_manager(db: Database, manager_id: str) -> AiRunOut:
    """Run the AI agent over this manager's submitted timesheets (only if an AI
    delegation is in force today)."""
    approved, held = 0, []
    rules = _active_ai_rules(db, manager_id)
    if rules is None:
        return AiRunOut(approved=0, held=[])
    for t in timesheet_repo.list_for_team(db, manager_id, status="submitted"):
        reasons = ai_review(db, t, rules)
        if reasons:
            held.append(AiHeld(timesheet_id=t["id"], employee=t["user_name"], week_start_date=_d(t["week_start_date"]), reasons=reasons))
        else:
            _auto_approve(db, manager_id, t)
            approved += 1
    return AiRunOut(approved=approved, held=held)


def on_submit(db: Database, timesheet: dict) -> dict:
    """Called right after an employee submits. If their manager has the AI agent
    switched on today, review it now: approve, or tell the manager why it was held."""
    employee = user_repo.get_by_id(db, timesheet["user_id"])
    manager_id = employee["manager_id"] if employee else None
    rules = _active_ai_rules(db, manager_id) if manager_id else None
    if rules is None:
        return timesheet
    reasons = ai_review(db, timesheet, rules)
    if not reasons:
        return _auto_approve(db, manager_id, timesheet)
    notification_service.notify(
        db, "ai_review_needed", manager_id,
        f"The AI agent left {employee['full_name']}'s timesheet (week of {str(timesheet['week_start_date'])[:10]}) "
        f"for you to review: {'; '.join(reasons)}.",
    )
    return timesheet

"""
Notifications an admin can switch on or off.

Every notification the app sends goes through `notify()`, which checks the settings first:
  - a catalog of notification types (below) says what exists, who gets it and the built-in default;
  - an admin can change `enabled` / `email_enabled` / the timing parameters globally, or for one
    organization (an organization's own setting beats the global one, which beats the built-in default);
  - a user in several organizations gets a notification if it's on for any of them.

"Event" notifications are sent at the moment something happens (submitted, approved, ...). "Reminder"
notifications are produced by `run_checks()` (called by the background job in notification_schedule.py
or by an admin from the settings page): it looks for overdue timesheets, approvals and tasks and sends a
reminder at most every `repeat_days` days, at most `max_reminders` times per item (tracked in notification_log).
"""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from app.db.database import Database
from app.dependencies import is_superuser
from app.gateway.errors import ForbiddenError, NotFoundError
from app.models.notification_setting import (
    NotificationParamOut,
    NotificationScopeOut,
    NotificationSettingOut,
    NotificationSettingsOut,
    NotificationSettingUpdate,
)
from app.repositories import delegation_repo, notification_repo, notification_setting_repo as repo, user_repo
from app.services import email_template, feature_service

log = logging.getLogger("tsheet.notifications")

REMINDER, EVENT = "Reminders", "Timesheet activity"

# params: (key, label, default, min, max, unit)
CATALOG: list[dict] = [
    {
        "key": "timesheet_overdue", "category": "Reminders", "name": "Overdue timesheet",
        "audience": "Employee",
        "description": "Reminds an employee whose timesheet for a finished week is still a draft (or was rejected and not resubmitted).",
        "default": True, "email": False,
        "params": [("grace_days", "Days after the week ends before the first reminder", 1, 0, 30, "days"),
                   ("repeat_days", "Days between reminders", 3, 1, 30, "days"),
                   ("max_reminders", "Maximum reminders per timesheet", 3, 1, 20, "")],
    },
    {
        "key": "team_timesheet_overdue", "category": "Reminders", "name": "Team overdue timesheets",
        "audience": "Manager",
        "description": "One digest to a manager listing the employees who report to them directly and have an overdue timesheet. Sent only to the manager.",
        "default": True, "email": True,
        "params": [("grace_days", "Days after the week ends before the first reminder", 1, 0, 30, "days"),
                   ("repeat_days", "Days between reminders", 3, 1, 30, "days"),
                   ("max_reminders", "Maximum reminders per week", 2, 1, 7, "")],
    },
    {
        "key": "approval_overdue", "category": "Reminders", "name": "Approval overdue",
        "audience": "Approver (manager, and anyone they delegated approvals to)",
        "description": "Reminds the approver about timesheets that have been waiting for approval too long.",
        "default": True, "email": False,
        "params": [("after_days", "Days waiting before the first reminder", 2, 0, 30, "days"),
                   ("repeat_days", "Days between reminders", 2, 1, 30, "days"),
                   ("max_reminders", "Maximum reminders per timesheet", 5, 1, 20, "")],
    },
    {
        "key": "approval_escalated", "category": "Reminders", "name": "Approval escalation",
        "audience": "Approver's manager",
        "description": "Tells the approver's own manager when a timesheet has waited a long time without being approved.",
        "default": False, "email": False,
        "params": [("after_days", "Days waiting before escalating", 5, 1, 60, "days"),
                   ("repeat_days", "Days between reminders", 3, 1, 30, "days"),
                   ("max_reminders", "Maximum reminders per timesheet", 2, 1, 20, "")],
    },
    {
        "key": "task_overdue", "category": "Reminders", "name": "Overdue task or milestone",
        "audience": "Task owner",
        "description": "Reminds the owner of a task or milestone that is past its due date and not finished.",
        "default": True, "email": False,
        "params": [("repeat_days", "Days between reminders", 3, 1, 30, "days"),
                   ("max_reminders", "Maximum reminders per task", 3, 1, 20, "")],
    },
    {
        "key": "timesheet_submitted", "category": "Timesheet activity", "name": "Timesheet submitted",
        "audience": "Approver", "description": "Tells the manager that an employee submitted a timesheet for approval.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "leave_requested", "category": "Timesheet activity", "name": "Leave requested",
        "audience": "Approver", "description": "Tells the approver that an employee asked for leave.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "leave_decided", "category": "Timesheet activity", "name": "Leave approved or rejected",
        "audience": "Employee", "description": "Tells the employee that their leave request was approved or rejected.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "timesheet_approved", "category": "Timesheet activity", "name": "Timesheet approved",
        "audience": "Employee", "description": "Tells the employee that their timesheet was approved.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "timesheet_rejected", "category": "Timesheet activity", "name": "Timesheet rejected",
        "audience": "Employee", "description": "Tells the employee that their timesheet was rejected, with the reason.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "timesheet_reopened", "category": "Timesheet activity", "name": "Approved timesheet reopened",
        "audience": "Employee", "description": "Tells the employee that an approved timesheet was reopened for editing.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "approval_delegated", "category": "Delegation & AI agent", "name": "Approvals delegated to you",
        "audience": "Delegate", "description": "Tells a manager that someone delegated their timesheet approvals to them.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "ai_auto_approved", "category": "Delegation & AI agent", "name": "AI agent approved a timesheet",
        "audience": "Employee", "description": "Tells the employee that the AI agent approved their timesheet.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "ai_review_needed", "category": "Delegation & AI agent", "name": "AI agent needs your review",
        "audience": "Manager", "description": "Tells the manager that the AI agent left a timesheet for them, with the reasons.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "task_assigned", "category": "Projects & integrations", "name": "Task assigned",
        "audience": "Task owner", "description": "Tells someone they were made the owner of a task or milestone.",
        "default": True, "email": False, "params": [],
    },
    {
        "key": "connector_failed", "category": "Projects & integrations", "name": "Scheduled import switched off",
        "audience": "Connector owner", "description": "Tells the owner that a scheduled import failed repeatedly and was switched off.",
        "default": True, "email": False, "params": [],
    },
]
BY_KEY = {c["key"]: c for c in CATALOG}


def _param_defaults(entry: dict) -> dict[str, int]:
    return {p[0]: p[2] for p in entry["params"]}


def _clamp_params(entry: dict, given: dict) -> dict[str, int]:
    out = _param_defaults(entry)
    for key, _label, default, lo, hi, _unit in entry["params"]:
        if key in given and given[key] is not None:
            try:
                out[key] = max(lo, min(hi, int(given[key])))
            except (TypeError, ValueError):
                out[key] = default
    return out


def _params_of(row: Optional[dict]) -> dict:
    import json
    if not row or not row.get("params"):
        return {}
    try:
        value = json.loads(row["params"]) if isinstance(row["params"], str) else row["params"]
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


# ------------------------------ resolution -----------------------------------

def _resolve(entry: dict, rows: list[Optional[dict]]) -> tuple[bool, bool, dict]:
    """First row that exists wins; with none, the catalog default."""
    for row in rows:
        if row is not None:
            return bool(row["enabled"]), bool(row["email_enabled"]), _clamp_params(entry, _params_of(row))
    return entry["default"], entry["email"], _param_defaults(entry)


def effective_for_scope(db: Database, type_key: str, scope: str) -> tuple[bool, bool, dict]:
    entry = BY_KEY[type_key]
    rows = [repo.get(db, scope, type_key)] if scope == "global" else [repo.get(db, scope, type_key), repo.get(db, "global", type_key)]
    return _resolve(entry, rows)


def effective_for_user(db: Database, type_key: str, user: dict) -> tuple[bool, bool, dict]:
    """Settings that apply to this recipient: their organization(s)' setting, else the global one."""
    orgs = feature_service.orgs_of_user(db, user)
    if not orgs:
        return effective_for_scope(db, type_key, "global")
    results = [effective_for_scope(db, type_key, o) for o in orgs]
    on = [r for r in results if r[0]]
    if not on:
        return results[0]
    return on[0][0], any(r[1] for r in on), on[0][2]


# --------------------------------- sending -----------------------------------

def notify(db: Database, type_key: str, user_id: Optional[str], message: str, *, subject: Optional[str] = None,
           email_body: Optional[str] = None, html_body: Optional[str] = None) -> bool:
    """Send one notification if the admin settings allow it. Returns True when it was created."""
    if not user_id or type_key not in BY_KEY:
        return False
    user = user_repo.get_by_id(db, user_id)
    if not user:
        return False
    enabled, email, _ = effective_for_user(db, type_key, user)
    if not enabled:
        return False
    notification_repo.create(db, user_id, message[:500])
    if email and user.get("email"):
        try:
            from app.services import mailer
            mailer.send_email(
                to_email=user["email"], subject=subject or f"Tsheet: {BY_KEY[type_key]['name']}", text_body=email_body or message,
                html_body=html_body or email_template.simple(BY_KEY[type_key]["name"], email_body or message),
            )
        except Exception:  # an email problem must never break the action that triggered it
            log.exception("Could not email notification %s to %s", type_key, user_id)
    return True


# ------------------------------ admin settings -------------------------------

def _scope_info(db: Database, admin: dict) -> tuple[list[dict], bool]:
    """(scopes this admin may edit, whether they can choose between them)."""
    if is_superuser(admin):
        scopes = [{"id": "global", "name": "All organizations (default)"}]
        scopes += [{"id": o["id"], "name": o["name"]} for o in repo.list_organizations(db)]
        return scopes, True
    if admin.get("organization_id"):
        org = db.fetch_one("SELECT id, name FROM organizations WHERE id = ?", (admin["organization_id"],))
        return ([{"id": org["id"], "name": org["name"]}] if org else []), False
    return [{"id": "global", "name": "All organizations (default)"}], False


def default_scope(db: Database, admin: dict) -> str:
    scopes, _ = _scope_info(db, admin)
    return scopes[0]["id"] if scopes else "global"


def _check_scope(db: Database, admin: dict, scope: str) -> dict:
    scopes, _ = _scope_info(db, admin)
    for s in scopes:
        if s["id"] == scope:
            return s
    raise ForbiddenError("You can't manage notification settings for that organization.")


def _view(db: Database, scope: str) -> list[NotificationSettingOut]:
    own = repo.list_scope(db, scope)
    glob = repo.list_scope(db, "global") if scope != "global" else {}
    out = []
    for c in CATALOG:
        row = own.get(c["key"])
        rows = [row] if scope == "global" else [row, glob.get(c["key"])]
        enabled, email, values = _resolve(c, rows)
        inherited = None
        if scope != "global":
            inherited = _resolve(c, [glob.get(c["key"])])[0]
        out.append(NotificationSettingOut(
            type_key=c["key"], name=c["name"], description=c["description"], category=c["category"],
            audience=c["audience"], enabled=enabled, email_enabled=email, default_enabled=c["default"],
            params=[NotificationParamOut(key=k, label=l, value=values[k], default=d, min=lo, max=hi, unit=u)
                    for k, l, d, lo, hi, u in c["params"]],
            customized=row is not None, inherited_enabled=inherited,
        ))
    return out


def get_settings(db: Database, admin: dict, scope: Optional[str]) -> NotificationSettingsOut:
    scope = scope or default_scope(db, admin)
    info = _check_scope(db, admin, scope)
    scopes, can_change = _scope_info(db, admin)
    return NotificationSettingsOut(
        scope=scope, scope_name=info["name"], can_change_scope=can_change,
        scopes=[NotificationScopeOut(**s) for s in scopes], settings=_view(db, scope),
    )


def update_setting(db: Database, admin: dict, scope: Optional[str], type_key: str, payload: NotificationSettingUpdate) -> NotificationSettingsOut:
    entry = BY_KEY.get(type_key)
    if not entry:
        raise NotFoundError("Unknown notification type.")
    scope = scope or default_scope(db, admin)
    _check_scope(db, admin, scope)
    enabled, email, values = effective_for_scope(db, type_key, scope)
    if payload.enabled is not None:
        enabled = payload.enabled
    if payload.email_enabled is not None:
        email = payload.email_enabled
    if payload.params:
        values = _clamp_params(entry, {**values, **payload.params})
    repo.upsert(db, scope=scope, type_key=type_key, enabled=enabled, email_enabled=email, params=values, updated_by=admin["id"])
    return get_settings(db, admin, scope)


def reset_setting(db: Database, admin: dict, scope: Optional[str], type_key: str) -> NotificationSettingsOut:
    if type_key not in BY_KEY:
        raise NotFoundError("Unknown notification type.")
    scope = scope or default_scope(db, admin)
    _check_scope(db, admin, scope)
    repo.delete(db, scope, type_key)
    return get_settings(db, admin, scope)


# ------------------------------- reminders -----------------------------------

def _parse(value) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).replace("T", " ")[:19]
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def _d(value) -> date:
    return value.date() if isinstance(value, datetime) else (value if isinstance(value, date) else date.fromisoformat(str(value)[:10]))


class _Run:
    """One pass of the reminder checks (caches the people it looks up)."""

    def __init__(self, db: Database, *, force: bool = False, allowed: Optional[set] = None):
        self.force = force        # "send now": ignore the first-reminder delay, spacing and cap
        self.allowed = allowed    # only these recipients (an organization's people); None = everyone
        self.db = db
        self.now = datetime.now(timezone.utc)
        self.counts: dict[str, int] = {}
        self.users: dict[str, Optional[dict]] = {}

    def user(self, user_id: Optional[str]) -> Optional[dict]:
        if not user_id:
            return None
        if user_id not in self.users:
            self.users[user_id] = user_repo.get_by_id(self.db, user_id)
        return self.users[user_id]

    def send(self, type_key: str, recipient_id: Optional[str], subject_key: str, message: str, *, waited_days: int, first_after: Optional[int] = None,
             subject: Optional[str] = None, email_body: Optional[str] = None, html_body: Optional[str] = None) -> None:
        """Sends the reminder if it is switched on for the recipient, due, and not over the limit."""
        if self.allowed is not None and recipient_id not in self.allowed:
            return
        recipient = self.user(recipient_id)
        if not recipient or not recipient.get("is_active", True):
            return
        enabled, _email, params = effective_for_user(self.db, type_key, recipient)
        if not enabled:
            return
        if self.force:
            if notify(self.db, type_key, recipient["id"], message, subject=subject, email_body=email_body, html_body=html_body):
                repo.bump_log(self.db, type_key, subject_key, recipient["id"])
                self.counts[type_key] = self.counts.get(type_key, 0) + 1
            return
        first = params.get("grace_days", params.get("after_days", 0)) if first_after is None else first_after
        if waited_days < first:
            return
        log_row = repo.get_log(self.db, type_key, subject_key, recipient["id"])
        if log_row:
            if log_row["send_count"] >= params.get("max_reminders", 1):
                return
            if self.now - _parse(log_row["last_sent_at"]) < timedelta(days=params.get("repeat_days", 1)):
                return
        if notify(self.db, type_key, recipient["id"], message, subject=subject, email_body=email_body, html_body=html_body):
            repo.bump_log(self.db, type_key, subject_key, recipient["id"])
            self.counts[type_key] = self.counts.get(type_key, 0) + 1


def run_checks(db: Database, *, only: Optional[str] = None, force: bool = False,
               allowed: Optional[set] = None) -> dict[str, int]:
    """Look for overdue timesheets, approvals and tasks and send the reminders that are due.
    `only` limits it to one reminder type; `force` sends it now to everyone it applies to, whatever was sent
    before; `allowed` limits the recipients (an organization's people)."""
    run = _Run(db, force=force, allowed=allowed)
    today = date.today()
    want = lambda key: only in (None, key)

    # Employees: finished weeks still not submitted.
    for t in (repo.overdue_timesheets(db, ended_before=today, ended_since=today - timedelta(days=28)) if want("timesheet_overdue") else []):
        end = _d(t["week_end_date"])
        week = str(t["week_start_date"])[:10]
        verb = "was rejected and needs changes" if t["status"] == "rejected" else "has not been submitted"
        run.send(
            "timesheet_overdue", t["user_id"], f"{t['id']}:{t['status']}",
            f"Your timesheet for the week of {week} {verb}. Please complete and submit it.",
            waited_days=(today - end).days,
        )

    # Managers: one digest of their direct reports who have an overdue timesheet (sent to the manager only).
    by_manager: dict[str, dict[str, dict]] = {}
    for t in (repo.overdue_timesheets(db, ended_before=today, ended_since=today - timedelta(days=28)) if want("team_timesheet_overdue") else []):
        if t.get("manager_id"):
            emp = by_manager.setdefault(t["manager_id"], {}).setdefault(t["user_id"], {"name": t["full_name"], "weeks": [], "ends": []})
            emp["weeks"].append(f"week of {str(t['week_start_date'])[:10]}" + (" (rejected)" if t["status"] == "rejected" else ""))
            emp["ends"].append(_d(t["week_end_date"]))
    iso = today.isocalendar()
    for manager_id, emps in by_manager.items():
        boss = run.user(manager_id)
        if not boss:
            continue
        people = sorted(emps.values(), key=lambda e: e["name"].lower())
        oldest = min(end for e in people for end in e["ends"])
        lines = [f"- {e['name']}: " + ", ".join(sorted(e["weeks"])) for e in people]
        n = len(people)
        run.send(
            "team_timesheet_overdue", manager_id, f"{manager_id}:{iso[0]}-W{iso[1]:02d}",
            f"{n} of your direct reports {'have' if n != 1 else 'has'} an overdue timesheet: "
            + ", ".join(e["name"] for e in people) + ".",
            waited_days=(today - oldest).days,
            subject=f"Tsheet: {n} overdue timesheet{'s' if n != 1 else ''} in your team",
            email_body=f"Hi {boss['full_name']},\n\nThese people who report to you have timesheets that are still not submitted:\n\n"
                       + "\n".join(lines) + "\n\nPlease follow up with them.",
            html_body=email_template.overdue_digest(boss["full_name"], [
                {"name": e["name"], "weeks": [w.replace("week of ", "") for w in sorted(e["weeks"])],
                 "oldest_days": (today - min(e["ends"])).days} for e in people]),
        )

    # Approvers: submitted timesheets waiting.
    for t in (repo.submitted_timesheets(db) if only in (None, "approval_overdue", "approval_escalated") else []):
        manager_id = t.get("manager_id")
        if not manager_id:
            continue
        waited = (run.now - _parse(t["submitted_at"])).days
        week = str(t["week_start_date"])[:10]
        subject = f"{t['id']}:{str(t['submitted_at'])[:19]}"
        recipients = {manager_id}
        for d in delegation_repo.list_active(db, today, manager_id=manager_id, mode="person"):
            if d.get("delegate_id"):
                recipients.add(d["delegate_id"])
        msg = f"{t['full_name']}'s timesheet for the week of {week} has been waiting for approval for {waited} day(s)."
        for rid in (recipients if want("approval_overdue") else ()):
            run.send("approval_overdue", rid, subject, msg, waited_days=waited)
        boss = run.user(manager_id)
        if boss and boss.get("manager_id") and want("approval_escalated"):
            run.send(
                "approval_escalated", boss["manager_id"], subject,
                f"{boss['full_name']} has not approved {t['full_name']}'s timesheet (week of {week}) for {waited} day(s).",
                waited_days=waited,
            )

    # Task / milestone owners.
    for task in (repo.overdue_tasks(db, today) if want("task_overdue") else []):
        due = _d(task["due_date"])
        kind = "milestone" if task.get("is_milestone") else "task"
        run.send(
            "task_overdue", task["owner_id"], f"{task['id']}:{due.isoformat()}",
            f"Your {kind} \"{task['name']}\" on {task['project_name']} was due {due.isoformat()} and is not finished.",
            waited_days=(today - due).days, first_after=0,
        )

    repo.purge_log(db, (run.now - timedelta(days=120)).strftime("%Y-%m-%d %H:%M:%S"))
    return run.counts


def send_now(db: Database, admin: dict, scope: Optional[str], type_key: Optional[str], force: bool) -> dict[str, int]:
    """Manual trigger from the settings page. Limited to the organization being viewed (or the admin's own)."""
    from app.services import org_scope
    if type_key is not None and (type_key not in BY_KEY or BY_KEY[type_key]["category"] != "Reminders"):
        raise NotFoundError("That notification can't be sent manually.")
    scope = scope or default_scope(db, admin)
    _check_scope(db, admin, scope)
    allowed: Optional[set] = None
    if is_superuser(admin):
        if scope not in (None, "global"):
            allowed = org_scope.org_user_ids(db, scope)
    else:
        allowed = org_scope.visible_user_ids(db, admin)
    return run_checks(db, only=type_key, force=force, allowed=allowed)

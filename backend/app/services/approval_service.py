"""Project approval hierarchy for timesheets.

A project can have approval levels: Level 1, Level 2, ... Each level has one or more people and any ONE of them is enough
for that level. When an employee submits a timesheet, every project on it starts at Level 1; once a level approves, that
project's hours move on to the next level, and when the last level has approved, the project is done. The timesheet is
approved when every project on it is done. A rejection at any level sends the whole timesheet back to the employee.

Projects without approvers keep the old behaviour: the employee's reporting manager approves those hours (one extra step
with no project of its own). A timesheet where NO project has approvers is not touched by any of this.

The chain is copied onto the timesheet when it is submitted (timesheet_approval_steps), so editing a project's approvers
only affects timesheets submitted afterwards.
"""
from typing import Optional

from app.gateway.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.repositories import approval_repo, timesheet_repo, user_repo
from app.services import delegation_service, notification_service

MAX_LEVELS = 5
MAX_PER_LEVEL = 10
_MGR = "__manager__"  # group key of the reporting-manager step (project_id NULL)


# ------------------------------------ project configuration ------------------------------------

def get_config(db, project_id: str) -> list[dict]:
    return [
        {"level": i, "approvers": [{"user_id": u["id"], "full_name": u["full_name"], "email": u["email"]} for u in lv]}
        for i, lv in enumerate(approval_repo.get_levels(db, project_id), start=1)
    ]


def set_config(db, project: dict, levels: list[list[str]], actor: dict) -> list[dict]:
    """Replaces the project's approval levels. `levels[0]` = Level 1."""
    from app.services import org_scope  # imported here so this module loads before org_scope in every deployment

    if len(levels) > MAX_LEVELS:
        raise AppError(f"A project can have at most {MAX_LEVELS} approval levels.", code="VALIDATION_ERROR", status_code=422)
    clean: list[list[str]] = []
    for i, ids in enumerate(levels, start=1):
        ids = list(dict.fromkeys(ids))  # no one twice in a level
        if not ids:
            raise AppError(f"Level {i} needs at least one approver (or remove the level).", code="VALIDATION_ERROR", status_code=422)
        if len(ids) > MAX_PER_LEVEL:
            raise AppError(f"Level {i} can have at most {MAX_PER_LEVEL} approvers.", code="VALIDATION_ERROR", status_code=422)
        for uid in ids:
            user = user_repo.get_by_id(db, uid)
            if not user or user.get("is_active") in (0, False) or user.get("removed_at"):
                raise NotFoundError("One of the approvers doesn't exist or is no longer active.")
            if user.get("role") != "manager":
                raise AppError(
                    f"{user.get('full_name', 'This person')} can't be an approver: only users with the Manager access level can.",
                    code="VALIDATION_ERROR", status_code=422,
                )
            proj_org = project.get("organization_id")
            if proj_org and user.get("organization_id") and user.get("organization_id") != proj_org:
                raise AppError(
                    f"{user.get('full_name', 'This person')} belongs to a different organization than this project.",
                    code="VALIDATION_ERROR", status_code=422,
                )
            try:
                org_scope.ensure_user(db, actor, uid)
            except NotFoundError:
                raise NotFoundError("An approver must belong to your organization.")
        clean.append(ids)
    approval_repo.set_levels(db, project["id"], clean)
    return get_config(db, project["id"])


# ------------------------------------ building a timesheet's chain ------------------------------------

def _group_key(step: dict) -> str:
    return step["project_id"] or _MGR


def _current(steps: list[dict]) -> list[dict]:
    """For each project (and the reporting-manager step), the lowest level still waiting."""
    groups: dict[str, list[dict]] = {}
    for s in steps:
        if s["status"] == "pending":
            groups.setdefault(_group_key(s), []).append(s)
    return [min(g, key=lambda s: s["level"]) for g in groups.values()]


def _settle(db, timesheet_id: str, employee_id: str) -> None:
    """Skips a level nobody can act on: everyone at it is the employee, or has already approved a lower level."""
    changed = True
    while changed:
        changed = False
        steps = approval_repo.list_steps(db, timesheet_id)
        for step in _current(steps):
            done_by = {s["acted_by"] for s in steps if _group_key(s) == _group_key(step) and s["status"] == "approved"}
            if not [u for u in step["approver_ids"] if u != employee_id and u not in done_by]:
                approval_repo.set_step_status(db, step["id"], "skipped")
                changed = True


def build_steps(db, timesheet: dict, employee: dict) -> bool:
    """Copies the approval chain of the projects on a just-submitted timesheet onto it. Returns False when none of its
    projects has approvers (the timesheet then follows the normal reporting-manager approval)."""
    entries = [e for e in timesheet_repo.list_entries(db, timesheet["id"]) if float(e["hours"]) > 0]
    project_ids = list(dict.fromkeys(e["project_id"] for e in entries))
    configured = approval_repo.level_user_ids(db, project_ids)
    steps: list[dict] = []
    fallback = []  # projects the reporting manager approves
    for pid in project_ids:
        levels = configured.get(pid) or []
        if not any(u != employee["id"] for lv in levels for u in lv):
            fallback.append(pid)  # no approvers, or the only approver is the employee themselves
            continue
        for i, lv in enumerate(levels, start=1):
            skip = not [u for u in lv if u != employee["id"]]
            steps.append({"project_id": pid, "level": i, "approver_ids": lv, "status": "skipped" if skip else "pending"})
    if not steps:
        approval_repo.clear_steps(db, timesheet["id"])
        return False
    if fallback and employee.get("manager_id"):
        steps.append({"project_id": None, "level": 1, "approver_ids": [employee["manager_id"]], "status": "pending"})
    approval_repo.replace_steps(db, timesheet["id"], steps)
    _settle(db, timesheet["id"], employee["id"])
    _notify_new(db, timesheet, employee, before=set())
    return True


# ------------------------------------ who can act ------------------------------------

def acts_for(db, user: dict) -> set[str]:
    """The user, plus every manager who has handed their approvals to them for now."""
    return {user["id"], *delegation_service.active_delegators(db, user["id"]).keys()}


def is_project_approver(db, user: dict) -> bool:
    """True when the user (or a manager who delegated to them) is an approver on at least one project."""
    return any(approval_repo.projects_with_approver(db, u) for u in acts_for(db, user))


def _may_act(db, user: dict, employee: dict, step: dict) -> bool:
    if user["id"] == employee["id"]:
        return False  # nobody approves their own hours
    if set(step["approver_ids"]) & acts_for(db, user):
        return True
    if user.get("role") == "admin":  # an Admin can unblock a timesheet (e.g. the approver left)
        from app.services import org_scope
        try:
            org_scope.ensure_user(db, user, employee["id"])
            return True
        except NotFoundError:
            return False
    return False


def can_review(db, viewer: dict, timesheet: dict, steps: Optional[list[dict]] = None) -> bool:
    if timesheet["status"] != "submitted":
        return False
    steps = approval_repo.list_steps(db, timesheet["id"]) if steps is None else steps
    employee = user_repo.get_by_id(db, timesheet["user_id"])
    return bool(employee) and any(_may_act(db, viewer, employee, s) for s in _current(steps))


def is_approver_of(db, viewer: dict, timesheet_id: str) -> bool:
    mine = acts_for(db, viewer)
    return any(set(s["approver_ids"]) & mine for s in approval_repo.list_steps(db, timesheet_id))


# ------------------------------------ acting ------------------------------------

def _label(step: dict) -> str:
    return f"{step['project_name']} · Level {step['level']}" if step["project_id"] else "Reporting manager"


def _name_list(db, ids: list[str]) -> list[str]:
    return [(user_repo.get_by_id(db, u) or {}).get("full_name", "?") for u in ids]


def _names(db, ids: list[str]) -> str:
    return ", ".join(_name_list(db, ids))


def _not_your_turn(db, user: dict, steps: list[dict]) -> AppError:
    mine = acts_for(db, user)
    waiting = [s for s in steps if s["status"] == "pending" and set(s["approver_ids"]) & mine]
    if waiting:
        s = waiting[0]
        ahead = [c for c in _current(steps) if _group_key(c) == _group_key(s)]
        by = f" ({_names(db, ahead[0]['approver_ids'])})" if ahead else ""
        return ConflictError(f"This is waiting for Level {ahead[0]['level'] if ahead else '?'}{by} on {s['project_name'] or 'the project'} first.")
    if any(set(s["approver_ids"]) & mine and s["status"] in ("approved", "skipped") for s in steps):
        return ConflictError("There is nothing left for you to approve on this timesheet.")
    return ForbiddenError("You're not an approver for this timesheet.")


def _actionable(db, reviewer: dict, timesheet: dict, project_id: Optional[str]) -> tuple[dict, list[dict], list[dict]]:
    if timesheet["status"] != "submitted":
        raise ConflictError("Only submitted timesheets can be reviewed.")
    if timesheet["user_id"] == reviewer["id"]:
        raise ForbiddenError("You can't review your own timesheet.")
    employee = user_repo.get_by_id(db, timesheet["user_id"])
    steps = approval_repo.list_steps(db, timesheet["id"])
    mine = [s for s in _current(steps) if _may_act(db, reviewer, employee, s) and (project_id is None or s["project_id"] == project_id)]
    if not mine:
        raise _not_your_turn(db, reviewer, steps)
    return employee, steps, mine


def approve(db, reviewer: dict, timesheet: dict, comment: Optional[str], project_id: Optional[str] = None) -> tuple[dict, bool]:
    """Approves the reviewer's part. Returns (timesheet row, True when that completed the whole timesheet)."""
    employee, steps, mine = _actionable(db, reviewer, timesheet, project_id)
    before = {s["id"] for s in _current(steps)}
    for s in mine:
        approval_repo.set_step_status(db, s["id"], "approved", reviewer["id"], comment)
    _settle(db, timesheet["id"], employee["id"])
    if not approval_repo.has_pending_steps(db, timesheet["id"]):
        return timesheet_repo.approve(db, timesheet["id"], reviewer["id"], comment), True
    _notify_new(db, timesheet, employee, before=before)
    week = str(timesheet["week_start_date"])[:10]
    notification_service.notify(
        db, "timesheet_approved", employee["id"],
        f"{reviewer['full_name']} approved part of your timesheet for the week of {week} ({', '.join(_label(s) for s in mine)}). "
        "It is now with the next approver.",
    )
    return timesheet_repo.get_by_id(db, timesheet["id"]), False


def reject(db, reviewer: dict, timesheet: dict, reason: str, project_id: Optional[str] = None) -> tuple[dict, str]:
    """Rejects the whole timesheet. Returns (timesheet row, where it was rejected, e.g. 'Website · Level 2')."""
    employee, steps, mine = _actionable(db, reviewer, timesheet, project_id)
    for s in mine:
        approval_repo.set_step_status(db, s["id"], "rejected", reviewer["id"], reason)
    approval_repo.cancel_pending(db, timesheet["id"])
    return timesheet_repo.reject(db, timesheet["id"], reviewer["id"], reason), ", ".join(_label(s) for s in mine)


def clear(db, timesheet_id: str) -> None:
    approval_repo.clear_steps(db, timesheet_id)


# ------------------------------------ notifications and display ------------------------------------

def _notify_new(db, timesheet: dict, employee: dict, *, before: set[str]) -> None:
    """Tells the people at each level that has just become the current one."""
    steps = approval_repo.list_steps(db, timesheet["id"])
    per_user: dict[str, list[str]] = {}
    for s in _current(steps):
        if s["id"] in before:
            continue
        for uid in s["approver_ids"]:
            if uid != employee["id"]:
                per_user.setdefault(uid, []).append(_label(s))
    week = str(timesheet["week_start_date"])[:10]
    for uid, labels in per_user.items():
        notification_service.notify(
            db, "timesheet_submitted", uid,
            f"{employee['full_name']} submitted a timesheet for the week of {week} for your approval ({', '.join(labels)}).",
        )


def steps_out(db, timesheet_id: str) -> list[dict]:
    steps = approval_repo.list_steps(db, timesheet_id)
    current = {s["id"] for s in _current(steps)}
    return [
        {
            "id": s["id"], "project_id": s["project_id"], "project_name": s["project_name"], "level": s["level"],
            "status": s["status"], "approver_ids": s["approver_ids"], "approvers": sorted(_name_list(db, s["approver_ids"])),
            "acted_by": s["acted_by"], "acted_by_name": s["acted_by_name"], "acted_at": s["acted_at"], "comment": s["comment"],
            "is_current": s["id"] in current,
        }
        for s in steps
    ]


def awaiting_text(steps: list[dict]) -> Optional[str]:
    """'Website · Level 2: Priya, Sam; Reporting manager: Dee' for a submitted timesheet, else None."""
    cur = [s for s in steps if s["is_current"]]
    if not cur:
        return None
    return "; ".join(
        (f"{s['project_name']} · Level {s['level']}" if s["project_id"] else "Reporting manager") + ": " + ", ".join(s["approvers"])
        for s in cur
    )

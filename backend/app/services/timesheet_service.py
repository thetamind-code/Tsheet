from datetime import date, timedelta

from app.db.database import Database
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError, UnauthorizedError
from app.models.timesheet import TimesheetUpsert
from app.repositories import approval_repo, leave_repository, assignment_repo, project_repo, timesheet_repo, user_repo
from app.services import approval_service, delegation_service, notification_service, rich_text, task_service


def _week_end(week_start: date) -> date:
    return week_start + timedelta(days=6)


def _hydrate(db: Database, timesheet: dict) -> dict:
    entries = timesheet_repo.list_entries(db, timesheet["id"])
    total_hours = sum(float(e["hours"]) for e in entries)
    steps = approval_service.steps_out(db, timesheet["id"])  # per-project approval progress (empty for the usual flow)
    awaiting = approval_service.awaiting_text(steps) if timesheet["status"] == "submitted" else None
    return {**timesheet, "entries": entries, "total_hours": total_hours, "approval_steps": steps, "awaiting": awaiting}


def _with_review_flag(db: Database, out: dict, timesheet: dict, viewer: dict) -> dict:
    """For a timesheet that goes through project approvers: can this viewer act on it right now?"""
    if out["approval_steps"]:
        out["can_review"] = approval_service.can_review(db, viewer, timesheet)
    return out


def _chain_above(managers: dict, user_id: str) -> list[str]:
    """Who the user reports to, then who that person reports to, and so on upwards."""
    chain: list[str] = []
    seen = {user_id}
    boss = managers.get(user_id)
    while boss and boss not in seen:
        chain.append(boss)
        seen.add(boss)
        boss = managers.get(boss)
    return chain


def _can_reopen(managers: dict, timesheet: dict, viewer: dict) -> bool:
    """Only someone ABOVE the employee's own manager can reopen an approved timesheet
    (the manager's manager, or higher). The employee's direct manager cannot."""
    if timesheet["status"] != "approved" or timesheet["user_id"] == viewer["id"]:
        return False
    return viewer["id"] in _chain_above(managers, timesheet["user_id"])[1:]


def get_owned_or_visible(db: Database, timesheet_id: str, current_user: dict) -> dict:
    timesheet = timesheet_repo.get_by_id(db, timesheet_id)
    if not timesheet:
        raise NotFoundError("Timesheet not found.")

    is_owner = timesheet["user_id"] == current_user["id"]
    is_reviewer = current_user["role"] in ("manager", "admin")
    if not (is_owner or is_reviewer or approval_service.is_approver_of(db, current_user, timesheet_id)):
        raise ForbiddenError("You don't have access to this timesheet.")
    out = _hydrate(db, timesheet)
    out["can_reopen"] = _can_reopen(timesheet_repo.manager_map(db), timesheet, current_user)
    return _with_review_flag(db, out, timesheet, current_user)


def list_mine(db: Database, current_user: dict) -> list[dict]:
    timesheets = timesheet_repo.list_for_user(db, current_user["id"])
    return [_hydrate(db, t) for t in timesheets]


def list_team(db: Database, manager: dict, *, status: str | None, search: str | None) -> list[dict]:
    """What is on this person's desk: their reports' timesheets (as before) and every timesheet that goes through a
    project they approve for. Someone who is only a project approver (not a manager) sees just the second kind."""
    is_reviewer = manager["role"] in ("manager", "admin")
    timesheets: list[dict] = []
    delegated_for: dict[str, str] = {}
    managers = timesheet_repo.manager_map(db)
    if is_reviewer:
        # An AI delegation catches anything submitted before it started.
        delegation_service.sweep_for_manager(db, manager["id"])
        timesheets = timesheet_repo.list_for_team(db, manager["id"], status=status, search=search, exclude_in_approval=False)
        # Timesheets of managers who delegated their approvals to this person for now.
        delegators = delegation_service.active_delegators(db, manager["id"])
        for boss_id, boss_name in delegators.items():
            for t in timesheet_repo.list_for_team(db, boss_id, status=status, search=search, exclude_in_approval=False):
                if t["user_id"] != manager["id"] and t["id"] not in delegated_for:
                    delegated_for[t["id"]] = boss_name
                    timesheets.append(t)
        # Their reports' reports (any depth) show up too, but only once approved - so
        # the manager's manager can see them and reopen one if needed.
        if status in (None, "approved"):
            direct = {t["user_id"] for t in timesheets}
            below, stack = set(), [manager["id"]]
            while stack:
                current = stack.pop()
                for uid, boss in managers.items():
                    if boss == current and uid not in below and uid != manager["id"]:
                        below.add(uid)
                        stack.append(uid)
            indirect = [uid for uid in below if managers.get(uid) != manager["id"]]
            timesheets = timesheets + timesheet_repo.list_for_users(db, indirect, status="approved", search=search)
    # Timesheets whose approval chain names this person (or a manager who handed their approvals to them).
    have = {t["id"] for t in timesheets}
    for tid in approval_repo.timesheet_ids_for_approvers(db, list(approval_service.acts_for(db, manager))):
        t = None if tid in have else timesheet_repo.get_by_id(db, tid)
        if not t or t["user_id"] == manager["id"] or (status and t["status"] != status):
            continue
        if search and search.lower() not in (t.get("user_name") or "").lower():
            continue
        timesheets.append(t)
        have.add(tid)
    timesheets.sort(key=lambda t: (str(t["submitted_at"] or ""), str(t["week_start_date"])), reverse=True)
    out = []
    for t in timesheets:
        h = _hydrate(db, t)
        h["can_reopen"] = _can_reopen(managers, t, manager)
        h["delegated_for"] = delegated_for.get(t["id"])
        _with_review_flag(db, h, t, manager)
        # In the "waiting for approval" list, only what this person can act on now (not what waits on another level).
        if status == "submitted" and h["approval_steps"] and not h["can_review"]:
            continue
        out.append(h)
    return out


def _block_leave_days(db: Database, user_id: str, entries) -> None:
    """No hours on a day covered by APPROVED full-day leave (half days still allow work on the other half)."""
    dated = sorted({e["entry_date"] if isinstance(e, dict) else e.entry_date
                    for e in entries if float(e["hours"] if isinstance(e, dict) else e.hours) > 0},
                   key=lambda d: str(d))
    if not dated:
        return
    first, last = date.fromisoformat(str(dated[0])[:10]), date.fromisoformat(str(dated[-1])[:10])
    ranges = leave_repository.approved_full_days(db, user_id, first, last)
    for d in dated:
        day = date.fromisoformat(str(d)[:10])
        if any(a <= day <= b for a, b in ranges):
            raise ConflictError(
                f"You have approved leave on {day.isoformat()} — hours can't be logged on that day. "
                "Remove the hours for that day and save again."
            )


def save_draft(db: Database, current_user: dict, payload: TimesheetUpsert) -> dict:
    week_start = payload.week_start_date
    week_end = _week_end(week_start)

    for entry in payload.entries:
        if not (week_start <= entry.entry_date <= week_end):
            raise ConflictError(f"Entry date {entry.entry_date} falls outside the selected week.")

    # Guard against logging (new or edited) hours against a project that's
    # archived/completed, or one the caller isn't currently assigned to —
    # the frontend's "Add project" list already filters to active projects
    # the caller belongs to, but this re-checks server-side so a stale
    # client, a project archived mid-edit, or a direct API call can't slip
    # entries through. Only distinct projects actually present in this
    # payload are checked, so removing a now-invalid row and resaving is
    # always the way out — never a serverside deadlock.
    for project_id in {e.project_id for e in payload.entries}:
        project = project_repo.get_by_id(db, project_id)
        if not project:
            raise NotFoundError("One of these projects no longer exists.")
        if project["status"] != "active":
            raise ConflictError(
                f"\"{project['name']}\" is {project['status']} — remove it from this timesheet before saving."
            )

    # Time can only be logged on a project on days covered by one of the
    # caller's assignments to it (start/end dates inclusive). Zero-hour
    # entries are ignored, so clearing a cell is always allowed.
    for entry in payload.entries:
        if entry.hours <= 0:
            continue
        if not assignment_repo.covering(db, entry.project_id, current_user["id"], entry.entry_date):
            project = project_repo.get_by_id(db, entry.project_id)
            raise ForbiddenError(
                f"You're not assigned to \"{project['name']}\" on {entry.entry_date} — "
                "hours can only be logged within your assignment's start and end dates."
            )

    _block_leave_days(db, current_user["id"], payload.entries)

    timesheet = timesheet_repo.get_or_create_draft(db, current_user["id"], week_start, week_end)
    if timesheet["status"] not in ("draft", "rejected"):
        raise ConflictError("Only draft or rejected timesheets can be edited. Submitted or approved timesheets are read-only.")

    # Hours logged against a task: it must be one of this project's open tasks. The entry then
    # carries the task's name, so reports and older screens keep showing it.
    entries = [e.model_dump() for e in payload.entries]
    tasks: dict[str, dict] = {}
    for e in entries:
        if e.get("task_id"):
            if e["task_id"] not in tasks:
                tasks[e["task_id"]] = task_service.validate_entry_task(
                    db, project_id=e["project_id"], task_id=e["task_id"], timesheet_id=timesheet["id"]
                )
            elif tasks[e["task_id"]]["project_id"] != e["project_id"]:
                raise NotFoundError("One of the selected tasks doesn't belong to its project. Pick the task again.")
            e["task_name"] = tasks[e["task_id"]]["name"]

    if any(e.get("is_overtime") for e in entries):
        available = assignment_repo.overtime_codes_for_user(db, current_user["id"])
        for e in entries:
            if e.get("is_overtime") and e["project_id"] not in available:
                raise ConflictError("Overtime hours can only be logged on a project that has overtime enabled on your bill code.")

    timesheet_repo.replace_entries(db, timesheet["id"], entries)
    if payload.employee_comment is not None:
        # The summary may carry formatting (bold, lists, colours...) - keep only the safe subset.
        comment = rich_text.sanitize(payload.employee_comment)
        if rich_text.is_blank(comment):
            comment = None
        elif len(comment) > rich_text.MAX_LENGTH:
            raise ConflictError("The weekly summary is too long. Shorten it or remove some formatting.")
        timesheet_repo.set_employee_comment(db, timesheet["id"], comment)

    return _hydrate(db, timesheet_repo.get_by_id(db, timesheet["id"]))


def submit(db: Database, current_user: dict, timesheet_id: str) -> dict:
    timesheet = timesheet_repo.get_by_id(db, timesheet_id)
    if not timesheet:
        raise NotFoundError("Timesheet not found.")
    if timesheet["user_id"] != current_user["id"]:
        raise ForbiddenError("You can only submit your own timesheet.")
    if timesheet["status"] not in ("draft", "rejected"):
        raise ConflictError("Only draft or rejected timesheets can be submitted.")

    _block_leave_days(db, current_user["id"], timesheet_repo.list_entries(db, timesheet_id))

    total = timesheet_repo.total_hours_for_entries(db, timesheet_id)
    if total <= 0:
        raise ConflictError("Cannot submit a timesheet with no hours logged.")

    updated = timesheet_repo.submit(db, timesheet_id)
    employee = user_repo.get_by_id(db, updated["user_id"])
    if employee and approval_service.build_steps(db, updated, employee):
        # A project on it has approvers: Level 1 of each was notified. The AI agent and the reporting manager's
        # approval don't apply to those hours.
        return _hydrate(db, updated)
    # If the manager has the AI agent switched on for today, it reviews this right away.
    updated = delegation_service.on_submit(db, updated)
    if updated["status"] == "submitted":  # not already handled by the AI agent
        employee = user_repo.get_by_id(db, updated["user_id"])
        if employee and employee.get("manager_id"):
            notification_service.notify(
                db, "timesheet_submitted", employee["manager_id"],
                f"{employee['full_name']} submitted a timesheet for the week of {str(updated['week_start_date'])[:10]} for your approval.",
            )
    return _hydrate(db, updated)


def approve(db: Database, reviewer: dict, timesheet_id: str, comment: str | None, project_id: str | None = None) -> dict:
    timesheet = timesheet_repo.get_by_id(db, timesheet_id)
    if timesheet and approval_repo.has_pending_steps(db, timesheet_id):
        updated, done = approval_service.approve(db, reviewer, timesheet, comment, project_id)
        if done:
            notification_service.notify(
                db, "timesheet_approved", timesheet["user_id"],
                f"Your timesheet for the week of {str(timesheet['week_start_date'])[:10]} is fully approved.",
            )
        return _with_review_flag(db, _hydrate(db, updated), updated, reviewer)
    _require_reviewer_role(reviewer)
    timesheet = _reviewable(db, timesheet_id, reviewer)
    updated = timesheet_repo.approve(db, timesheet_id, reviewer["id"], comment)
    notification_service.notify(
        db, "timesheet_approved", timesheet["user_id"],
        f"{reviewer['full_name']} approved your timesheet for the week of {str(timesheet['week_start_date'])[:10]}.",
    )
    return _hydrate(db, updated)


def reject(db: Database, reviewer: dict, timesheet_id: str, reason: str, project_id: str | None = None) -> dict:
    timesheet = timesheet_repo.get_by_id(db, timesheet_id)
    where = ""
    if timesheet and approval_repo.has_pending_steps(db, timesheet_id):
        updated, place = approval_service.reject(db, reviewer, timesheet, reason, project_id)
        where = f" ({place})"
    else:
        _require_reviewer_role(reviewer)
        timesheet = _reviewable(db, timesheet_id, reviewer)
        updated = timesheet_repo.reject(db, timesheet_id, reviewer["id"], reason)
    notification_service.notify(
        db, "timesheet_rejected", timesheet["user_id"],
        f"{reviewer['full_name']} rejected your timesheet for the week of {str(timesheet['week_start_date'])[:10]}{where}: {reason}",
    )
    return _hydrate(db, updated)


def _require_reviewer_role(reviewer: dict) -> None:
    if reviewer["role"] not in ("manager", "admin"):
        raise ForbiddenError("Only managers, admins and a project's approvers can review timesheets.")


def reopen(db: Database, reviewer: dict, timesheet_id: str) -> dict:
    timesheet = timesheet_repo.get_by_id(db, timesheet_id)
    if not timesheet:
        raise NotFoundError("Timesheet not found.")
    if timesheet["status"] != "approved":
        raise ConflictError("Only approved timesheets can be reopened.")
    if not _can_reopen(timesheet_repo.manager_map(db), timesheet, reviewer):
        raise ForbiddenError("Only the employee's manager's manager (or someone above them) can reopen an approved timesheet.")
    updated = timesheet_repo.reopen(db, timesheet_id)
    approval_service.clear(db, timesheet_id)  # it starts again from Level 1 when resubmitted
    notification_service.notify(
        db,
        "timesheet_reopened",
        timesheet["user_id"],
        f"{reviewer['full_name']} reopened your timesheet for the week of {str(timesheet['week_start_date'])[:10]}. You can edit and resubmit it.",
    )
    return _hydrate(db, updated)


def _reviewable(db: Database, timesheet_id: str, reviewer: dict) -> dict:
    timesheet = timesheet_repo.get_by_id(db, timesheet_id)
    if not timesheet:
        raise NotFoundError("Timesheet not found.")
    # Managers submit timesheets too now — nobody approves or rejects their own.
    if timesheet["user_id"] == reviewer["id"]:
        raise ForbiddenError("You can't review your own timesheet.")
    if timesheet["status"] == "draft":
        # An overdue timesheet (a draft for a week that has already ended) can be approved or rejected by the
        # manager directly, so it doesn't stay "Overdue" forever; it needs hours to be worth approving.
        ended = date.fromisoformat(str(timesheet["week_end_date"])[:10]) < date.today()
        if not ended:
            raise ConflictError("This week isn't over yet, and the timesheet hasn't been submitted.")
        if timesheet_repo.total_hours_for_entries(db, timesheet_id) <= 0:
            raise ConflictError("This timesheet has no hours logged.")
    elif timesheet["status"] != "submitted":
        raise ConflictError("Only submitted or overdue timesheets can be reviewed.")
    return timesheet

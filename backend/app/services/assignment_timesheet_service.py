"""
Timesheets for a project assignment.

Creating an assignment creates a draft timesheet for every week of its period
and fills each working day (Mon-Fri) with the project's bill hours (set on the
project, e.g. 8 or 9). The person can then review, adjust and submit them.
  * Hours the person already entered for that project and day are never changed.
  * Submitted / approved timesheets are left alone.
  * Only active projects are filled.
Deleting an assignment takes its untouched draft hours back out (only for days
no other assignment on the project still covers).
"""
from datetime import date, timedelta

from app.db.database import Database
from app.repositories import assignment_repo, project_repo, timesheet_repo


def _d(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def fill_for_assignment(db: Database, assignment: dict) -> tuple[int, int]:
    """Create the weekly drafts and fill them. Returns (timesheets touched, hours entries added)."""
    project = project_repo.get_by_id(db, assignment["project_id"])
    if not project or project["status"] != "active":
        return 0, 0
    hours = float(project.get("bill_hours") or 8)
    start, end = _d(assignment["start_date"]), _d(assignment["end_date"])

    weeks: dict[date, list[date]] = {}
    day = start
    while day <= end:
        if day.weekday() < 5:  # Mon-Fri
            weeks.setdefault(day - timedelta(days=day.weekday()), []).append(day)
        day += timedelta(days=1)

    touched = added = 0
    for week_start, days in sorted(weeks.items()):
        timesheet = timesheet_repo.get_or_create_draft(
            db, assignment["user_id"], week_start.isoformat(), (week_start + timedelta(days=6)).isoformat()
        )
        if timesheet["status"] not in ("draft", "rejected"):
            continue
        touched += 1
        for d in days:
            if timesheet_repo.get_entry(db, timesheet["id"], assignment["project_id"], d):
                continue
            timesheet_repo.add_entry(db, timesheet["id"], assignment["project_id"], d, hours)
            added += 1
    return touched, added


def clear_for_assignment(db: Database, assignment: dict) -> None:
    """Take an (already deleted) assignment's hours back out of editable timesheets."""
    user_id, project_id = assignment["user_id"], assignment["project_id"]
    sheets: set[str] = set()
    for e in timesheet_repo.list_editable_entries(db, user_id, project_id, assignment["start_date"], assignment["end_date"]):
        if assignment_repo.covering(db, project_id, user_id, _d(e["entry_date"])):
            continue  # another assignment still covers this day
        timesheet_repo.delete_entry(db, e["id"])
        sheets.add(e["timesheet_id"])
    for timesheet_id in sheets:
        timesheet_repo.delete_if_blank_draft(db, timesheet_id)

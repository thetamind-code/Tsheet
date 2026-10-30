"""
Creates draft timesheets for assignments that already exist: one per week of
each assignment's period, with every working day (Mon-Fri) filled with the
project's bill hours. Hours already entered are never changed, and submitted /
approved timesheets are skipped, so it is safe to re-run.

New assignments do this automatically; run this once for the ones made before.

Usage:
    python -m scripts.backfill_assignment_timesheets
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.database import get_connection
from app.repositories import assignment_repo
from app.services import assignment_timesheet_service


def main():
    total_sheets = total_entries = 0
    with get_connection() as db:
        assignments = assignment_repo.list_assignments(db)
        for a in assignments:
            sheets, entries = assignment_timesheet_service.fill_for_assignment(db, a)
            total_sheets += sheets
            total_entries += entries
        db.commit()
    print(f"{len(assignments)} assignment(s) checked: {total_entries} day(s) filled across {total_sheets} weekly timesheet(s).")


if __name__ == "__main__":
    main()

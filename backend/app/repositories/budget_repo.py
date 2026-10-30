"""Raw, parameterized SQL for project budgets and the numbers they're compared with."""
from typing import Optional

from app.core.security import utcnow_iso
from app.db.database import Database


def get(db: Database, project_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM project_budgets WHERE project_id = ?", (project_id,))


def save(db: Database, project_id: str, budget_hours: Optional[float], budget_amount: Optional[float], alert_pct: float) -> None:
    now = utcnow_iso()
    if get(db, project_id):
        db.execute_write(
            "UPDATE project_budgets SET budget_hours = ?, budget_amount = ?, alert_pct = ?, updated_at = ? WHERE project_id = ?",
            (budget_hours, budget_amount, alert_pct, now, project_id),
        )
    else:
        db.execute_write(
            "INSERT INTO project_budgets (project_id, budget_hours, budget_amount, alert_pct, updated_at) VALUES (?, ?, ?, ?, ?)",
            (project_id, budget_hours, budget_amount, alert_pct, now),
        )


def delete(db: Database, project_id: str) -> None:
    db.execute_write("DELETE FROM project_budgets WHERE project_id = ?", (project_id,))


def all_budgets(db: Database) -> dict[str, dict]:
    return {r["project_id"]: r for r in db.fetch_all("SELECT * FROM project_budgets")}


def entries_for_project(db: Database, project_id: str) -> list[dict]:
    """Every hour logged on the project, with who logged it and the timesheet's status."""
    return db.fetch_all(
        """
        SELECT e.entry_date, e.hours, e.task_id, t.user_id, t.status
        FROM timesheet_entries e JOIN timesheets t ON t.id = e.timesheet_id
        WHERE e.project_id = ? AND e.hours > 0
        """,
        (project_id,),
    )


def billed_hours(db: Database, project_id: str) -> float:
    """Hours on the project's billing runs that are ready for / already sent to invoicing."""
    row = db.fetch_one(
        """
        SELECT COALESCE(SUM(l.hours), 0) AS total
        FROM billing_lines l JOIN billing_runs r ON r.id = l.run_id
        WHERE r.project_id = ? AND r.status IN ('ready', 'invoiced') AND l.kind = 'effort'
        """,
        (project_id,),
    )
    return float(row["total"] or 0)

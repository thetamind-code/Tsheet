"""Organization-wide timesheet aggregates for the admin Reports tab (read-only,
raw parameterized SQL, valid on both SQLite and MySQL)."""
from datetime import date

from app.db.database import Database

# Optional organization filter: only time logged on that organization's projects. The marker is a
# placeholder in the SQL, so the clause is always present and a NULL organization means "no filter".
_ORG_PROJECT = " AND (? IS NULL OR p.organization_id = ?)"
_ORG_ENTRY = " AND (? IS NULL OR e.project_id IN (SELECT id FROM projects WHERE organization_id = ?))"


def _org_params(organization_id: str | None) -> tuple:
    return (organization_id, organization_id)


def hours_by_week(db: Database, since: date, organization_id: str | None = None) -> list[dict]:
    return db.fetch_all(
        """
        SELECT t.week_start_date AS week_start_date,
               SUM(e.hours) AS hours,
               SUM(CASE WHEN t.status = 'approved' THEN e.hours ELSE 0 END) AS approved_hours
        FROM timesheets t
        JOIN timesheet_entries e ON e.timesheet_id = t.id
        WHERE t.week_start_date >= ?""" + _ORG_ENTRY + """
        GROUP BY t.week_start_date
        ORDER BY t.week_start_date
        """,
        (since.isoformat(), *_org_params(organization_id)),
    )


def timesheets_by_status(db: Database, organization_id: str | None = None) -> list[dict]:
    if organization_id:
        return db.fetch_all(
            "SELECT t.status AS status, COUNT(*) AS n FROM timesheets t WHERE EXISTS (SELECT 1 FROM timesheet_entries e "
            "JOIN projects p ON p.id = e.project_id WHERE e.timesheet_id = t.id AND p.organization_id = ?) GROUP BY t.status",
            (organization_id,),
        )
    return db.fetch_all("SELECT status, COUNT(*) AS n FROM timesheets GROUP BY status")


def hours_by_project(db: Database, since: date, limit: int = 10, organization_id: str | None = None) -> list[dict]:
    return db.fetch_all(
        f"""
        SELECT p.name AS name, SUM(e.hours) AS hours
        FROM timesheet_entries e
        JOIN projects p ON p.id = e.project_id
        WHERE e.entry_date >= ?""" + _ORG_PROJECT + f"""
        GROUP BY p.id, p.name
        ORDER BY hours DESC
        LIMIT {int(limit)}
        """,
        (since.isoformat(), *_org_params(organization_id)),
    )


def hours_by_user(db: Database, since: date, limit: int = 10, organization_id: str | None = None) -> list[dict]:
    return db.fetch_all(
        f"""
        SELECT u.full_name AS name, SUM(e.hours) AS hours
        FROM timesheet_entries e
        JOIN timesheets t ON t.id = e.timesheet_id
        JOIN users u ON u.id = t.user_id
        JOIN projects p ON p.id = e.project_id
        WHERE e.entry_date >= ?""" + _ORG_PROJECT + f"""
        GROUP BY u.id, u.full_name
        ORDER BY hours DESC
        LIMIT {int(limit)}
        """,
        (since.isoformat(), *_org_params(organization_id)),
    )


def people(db: Database) -> list[dict]:
    """The people whose time is measured for utilization: employees (managers and admins are not)."""
    return db.fetch_all(
        """
        SELECT u.id, u.full_name AS name, u.manager_id, u.created_at, m.full_name AS manager_name
        FROM users u LEFT JOIN users m ON m.id = u.manager_id
        WHERE u.role = 'employee'
        """
    )


def entries_between(db: Database, first_week: date, last_week: date, organization_id: str | None = None) -> list[dict]:
    """Logged time (any timesheet status) for weeks starting first_week..last_week."""
    return db.fetch_all(
        """
        SELECT t.user_id AS user_id, t.week_start_date AS week_start_date, e.project_id AS project_id,
               e.entry_date AS entry_date, e.hours AS hours, e.is_overtime AS is_overtime
        FROM timesheet_entries e
        JOIN timesheets t ON t.id = e.timesheet_id
        WHERE t.week_start_date >= ? AND t.week_start_date <= ? AND e.hours > 0""" + _ORG_ENTRY + """
        """,
        (first_week.isoformat(), last_week.isoformat(), *_org_params(organization_id)),
    )


def assignment_bill_types(db: Database) -> list[dict]:
    """Every assignment with the bill type of its bill code (to tell billable from non-billable hours)."""
    return db.fetch_all(
        """
        SELECT a.user_id, a.project_id, a.start_date, a.end_date, bc.bill_type
        FROM project_assignments a JOIN bill_codes bc ON bc.id = a.bill_code_id
        """
    )

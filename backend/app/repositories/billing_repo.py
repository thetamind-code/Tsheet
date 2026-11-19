"""Raw, parameterized SQL for billing (settings, runs, lines)."""
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

# ---- settings / projects ------------------------------------------------------


def list_projects(db: Database, *, manager_id: Optional[str], organization_id: Optional[str] = None) -> list[dict]:
    """Projects with their billing settings; `manager_id` None = every project (admin)."""
    query = """
        SELECT p.id AS project_id, p.name AS project_name, p.client_name, p.status, u.full_name AS manager_name,
               COALESCE(s.billing_model, 'time_material') AS billing_model, s.fixed_price, s.budgeted_cost,
               COALESCE(os.currency, 'INR') AS currency
        FROM projects p
        LEFT JOIN users u ON u.id = p.manager_id
        LEFT JOIN project_billing_settings s ON s.project_id = p.id
        LEFT JOIN organization_settings os ON os.organization_id = p.organization_id
    """
    params: list = []
    clauses: list[str] = []
    if manager_id:
        clauses.append("p.manager_id = ?")
        params.append(manager_id)
    if organization_id:
        clauses.append("p.organization_id = ?")
        params.append(organization_id)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY p.name"
    return db.fetch_all(query, params)


def org_currency(db: Database, project_id: str) -> str:
    """Billing and invoices are always in the currency set in Org Settings for the project's organization (INR until set)."""
    org = db.fetch_one(
        "SELECT os.currency AS currency FROM projects p JOIN organization_settings os ON os.organization_id = p.organization_id "
        "WHERE p.id = ?", (project_id,))
    return (org or {}).get("currency") or "INR"


def get_settings(db: Database, project_id: str) -> dict:
    row = db.fetch_one("SELECT * FROM project_billing_settings WHERE project_id = ?", (project_id,))
    base = row or {"project_id": project_id, "billing_model": "time_material", "fixed_price": None, "budgeted_cost": None}
    return {**base, "currency": org_currency(db, project_id)}  # a project-level currency is no longer used


def save_settings(db: Database, project_id: str, model: str, fixed_price: Optional[float],
                  budgeted_cost: Optional[float], currency: str) -> None:
    now = utcnow_iso()
    if db.fetch_one("SELECT project_id FROM project_billing_settings WHERE project_id = ?", (project_id,)):
        db.execute_write(
            """
            UPDATE project_billing_settings
            SET billing_model = ?, fixed_price = ?, budgeted_cost = ?, currency = ?, updated_at = ? WHERE project_id = ?
            """,
            (model, fixed_price, budgeted_cost, currency, now, project_id),
        )
    else:
        db.execute_write(
            """
            INSERT INTO project_billing_settings (project_id, billing_model, fixed_price, budgeted_cost, currency, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (project_id, model, fixed_price, budgeted_cost, currency, now),
        )


def billed_to_date(db: Database, project_id: str) -> float:
    """Total of this project's runs that are ready for / already sent to invoicing."""
    row = db.fetch_one(
        """
        SELECT COALESCE(SUM(l.amount), 0) AS total
        FROM billing_lines l JOIN billing_runs r ON r.id = l.run_id
        WHERE r.project_id = ? AND r.status IN ('ready', 'invoiced') AND (r.billing_model = 'time_material' AND l.kind <> 'fixed' OR r.billing_model = 'fixed_price' AND l.kind = 'fixed')
        """,
        (project_id,),
    )
    return float(row["total"] or 0)


# ---- effort source data -------------------------------------------------------


def entries_in_period(db: Database, project_id: str, start: date, end: date) -> list[dict]:
    return db.fetch_all(
        """
        SELECT e.entry_date, e.hours, e.is_overtime, t.user_id, t.status, u.full_name AS user_name
        FROM timesheet_entries e
        JOIN timesheets t ON t.id = e.timesheet_id
        JOIN users u ON u.id = t.user_id
        WHERE e.project_id = ? AND e.entry_date >= ? AND e.entry_date <= ? AND e.hours > 0
        """,
        (project_id, start.isoformat(), end.isoformat()),
    )


def project_assignments(db: Database, project_id: str) -> list[dict]:
    return db.fetch_all(
        """
        SELECT a.user_id, a.bill_rate, a.start_date, a.end_date, bc.code AS bill_code, bc.bill_type,
               CASE WHEN pb.overtime_enabled = 1 THEN pb.overtime_percent END AS ot_percent
        FROM project_assignments a
        JOIN bill_codes bc ON bc.id = a.bill_code_id
        LEFT JOIN project_bill_codes pb ON pb.project_id = a.project_id AND pb.bill_code_id = a.bill_code_id
        WHERE a.project_id = ?
        """,
        (project_id,),
    )


# ---- runs ---------------------------------------------------------------------

_RUN_SELECT = """
    SELECT r.*, p.name AS project_name, p.client_name, p.manager_id AS project_manager_id,
           COALESCE((SELECT SUM(l.amount) FROM billing_lines l
                     WHERE l.run_id = r.id AND (r.billing_model = 'time_material' AND l.kind <> 'fixed' OR r.billing_model = 'fixed_price' AND l.kind = 'fixed')), 0) AS total
    FROM billing_runs r JOIN projects p ON p.id = r.project_id
"""


def get_run(db: Database, run_id: str) -> Optional[dict]:
    return db.fetch_one(_RUN_SELECT + " WHERE r.id = ?", (run_id,))


def list_runs(db: Database, *, manager_id: Optional[str], project_id: Optional[str] = None,
              organization_id: Optional[str] = None) -> list[dict]:
    query = _RUN_SELECT + " WHERE 1 = 1"
    params: list = []
    if manager_id:
        query += " AND p.manager_id = ?"
        params.append(manager_id)
    if project_id:
        query += " AND r.project_id = ?"
        params.append(project_id)
    if organization_id:
        query += " AND p.organization_id = ?"
        params.append(organization_id)
    query += " ORDER BY r.period_start DESC, r.created_at DESC"
    return db.fetch_all(query, params)


def has_overlap(db: Database, project_id: str, start: date, end: date) -> bool:
    return db.fetch_one(
        "SELECT id FROM billing_runs WHERE project_id = ? AND period_start <= ? AND period_end >= ?",
        (project_id, end.isoformat(), start.isoformat()),
    ) is not None


def create_run(db: Database, *, project_id: str, start: date, end: date, model: str, currency: str,
               notes: Optional[str], created_by: str) -> str:
    run_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO billing_runs (id, project_id, period_start, period_end, billing_model, currency, status, notes,
                                  created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?)
        """,
        (run_id, project_id, start.isoformat(), end.isoformat(), model, currency, notes, created_by, now, now),
    )
    return run_id


def update_run(db: Database, run_id: str, fields: dict) -> None:
    if not fields:
        return
    fields = {**fields, "updated_at": utcnow_iso()}
    sets = ", ".join(f"{k} = ?" for k in fields)
    db.execute_write(f"UPDATE billing_runs SET {sets} WHERE id = ?", (*fields.values(), run_id))


def delete_run(db: Database, run_id: str) -> None:
    db.execute_write("DELETE FROM billing_lines WHERE run_id = ?", (run_id,))
    db.execute_write("DELETE FROM billing_runs WHERE id = ?", (run_id,))


# ---- lines --------------------------------------------------------------------


def list_lines(db: Database, run_id: str) -> list[dict]:
    return db.fetch_all(
        "SELECT * FROM billing_lines WHERE run_id = ? ORDER BY sort_order, created_at, id", (run_id,)
    )


def get_line(db: Database, line_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM billing_lines WHERE id = ?", (line_id,))


def add_line(db: Database, run_id: str, *, kind: str, description: str, amount: float, sort_order: int = 0,
             line_date=None, user_id=None, user_name=None, bill_code=None, hours=None, rate=None,
             cost=None, markup_pct=None) -> str:
    line_id = new_uuid()
    db.execute_write(
        """
        INSERT INTO billing_lines (id, run_id, kind, description, line_date, user_id, user_name, bill_code, hours, rate,
                                   cost, markup_pct, amount, sort_order, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (line_id, run_id, kind, description, line_date.isoformat() if line_date else None, user_id, user_name,
         bill_code, hours, rate, cost, markup_pct, amount, sort_order, utcnow_iso()),
    )
    return line_id


def update_line(db: Database, line_id: str, *, description: str, line_date, cost, markup_pct, amount: float) -> None:
    db.execute_write(
        "UPDATE billing_lines SET description = ?, line_date = ?, cost = ?, markup_pct = ?, amount = ? WHERE id = ?",
        (description, line_date.isoformat() if line_date else None, cost, markup_pct, amount, line_id),
    )


def delete_line(db: Database, line_id: str) -> None:
    db.execute_write("DELETE FROM billing_lines WHERE id = ?", (line_id,))


def delete_effort_lines(db: Database, run_id: str) -> None:
    db.execute_write("DELETE FROM billing_lines WHERE run_id = ? AND kind = 'effort'", (run_id,))


def fixed_billed_elsewhere(db: Database, project_id: str, exclude_run_id: str) -> float:
    row = db.fetch_one(
        """
        SELECT COALESCE(SUM(l.amount), 0) AS total
        FROM billing_lines l JOIN billing_runs r ON r.id = l.run_id
        WHERE r.project_id = ? AND r.id <> ? AND l.kind = 'fixed'
        """,
        (project_id, exclude_run_id),
    )
    return float(row["total"] or 0)


def totals_by_kind_through(db: Database, project_id: str, through: date) -> dict[str, float]:
    """Sum of line amounts by kind over the project's runs whose period ends on or before `through`."""
    rows = db.fetch_all(
        """
        SELECT l.kind, COALESCE(SUM(l.amount), 0) AS total
        FROM billing_lines l JOIN billing_runs r ON r.id = l.run_id
        WHERE r.project_id = ? AND r.period_end <= ?
        GROUP BY l.kind
        """,
        (project_id, through.isoformat()),
    )
    return {r["kind"]: float(r["total"] or 0) for r in rows}


def invoice_for_run(db: Database, run_id: str) -> Optional[dict]:
    """The live (non-void) invoice created from this run, if any."""
    try:
        return db.fetch_one("SELECT id, invoice_number FROM invoices WHERE run_id = ? AND status <> 'void'", (run_id,))
    except Exception:  # the invoices table doesn't exist until migrate_invoices has been run
        return None

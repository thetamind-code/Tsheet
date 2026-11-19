"""Raw, parameterized SQL for `invoices` and `invoice_items`."""
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_SELECT = """
    SELECT i.*, p.manager_id AS project_manager_id, p.project_code AS project_code, o.name AS organization_name,
           r.period_start, r.period_end, r.billing_model
    FROM invoices i
    JOIN projects p ON p.id = i.project_id
    LEFT JOIN organizations o ON o.id = p.organization_id
    JOIN billing_runs r ON r.id = i.run_id
"""


def get(db: Database, invoice_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT + " WHERE i.id = ?", (invoice_id,))


def list_all(db: Database, *, manager_id: Optional[str], status: Optional[str] = None,
             project_id: Optional[str] = None, organization_id: Optional[str] = None) -> list[dict]:
    query = _SELECT + " WHERE 1 = 1"
    params: list = []
    if organization_id:
        query += " AND p.organization_id = ?"
        params.append(organization_id)
    if manager_id:
        query += " AND p.manager_id = ?"
        params.append(manager_id)
    if status:
        query += " AND i.status = ?"
        params.append(status)
    if project_id:
        query += " AND i.project_id = ?"
        params.append(project_id)
    query += " ORDER BY i.issue_date DESC, i.invoice_number DESC"
    return db.fetch_all(query, params)


def active_for_run(db: Database, run_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT id, invoice_number FROM invoices WHERE run_id = ? AND status <> 'void'", (run_id,))


def next_number(db: Database, year: int) -> str:
    prefix = f"INV-{year}-"
    rows = db.fetch_all("SELECT invoice_number FROM invoices WHERE invoice_number LIKE ?", (prefix + "%",))
    highest = 0
    for r in rows:
        try:
            highest = max(highest, int(str(r["invoice_number"])[len(prefix):]))
        except ValueError:
            continue
    return f"{prefix}{highest + 1:04d}"


def create(db: Database, *, number: str, run_id: str, project_id: str, project_name: str, issuer_name: Optional[str],
           bill_to_name: str, bill_to_address: Optional[str], issue: date, due: date, currency: str, tax_pct: float,
           subtotal: float, tax_amount: float, total: float, notes: Optional[str], created_by: str) -> str:
    invoice_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO invoices (id, invoice_number, run_id, project_id, project_name, issuer_name, bill_to_name,
                              bill_to_address, issue_date, due_date, currency, status, tax_pct, subtotal, tax_amount,
                              total, notes, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (invoice_id, number, run_id, project_id, project_name, issuer_name, bill_to_name, bill_to_address,
         issue.isoformat(), due.isoformat(), currency, tax_pct, subtotal, tax_amount, total, notes, created_by, now, now),
    )
    return invoice_id


def add_item(db: Database, invoice_id: str, *, kind: str, description: str, quantity: float, unit: Optional[str],
             unit_price: float, amount: float, sort_order: int) -> None:
    db.execute_write(
        """
        INSERT INTO invoice_items (id, invoice_id, kind, description, quantity, unit, unit_price, amount, sort_order)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (new_uuid(), invoice_id, kind, description, quantity, unit, unit_price, amount, sort_order),
    )


def items(db: Database, invoice_id: str) -> list[dict]:
    return db.fetch_all("SELECT * FROM invoice_items WHERE invoice_id = ? ORDER BY sort_order, id", (invoice_id,))


def set_status(db: Database, invoice_id: str, status: str, paid_at: Optional[date] = None) -> None:
    db.execute_write(
        "UPDATE invoices SET status = ?, paid_at = ?, updated_at = ? WHERE id = ?",
        (status, paid_at.isoformat() if paid_at else None, utcnow_iso(), invoice_id),
    )

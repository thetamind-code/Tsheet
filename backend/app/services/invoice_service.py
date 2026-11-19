"""Invoicing.

An invoice is created from a billing run that is Ready for invoicing. Its items
are a snapshot of what the run bills:
  * Time & Material: each person's hours at their rate, expenses (with markup) and adjustments,
  * Fixed Price: the fixed-price lines are billed; the effort / expense / adjustment breakup is listed as
    "included" items (covered by the price, not added to the subtotal).
Tax (e.g. GST) is added on top of the subtotal. Creating the invoice moves the run to Invoiced;
voiding the invoice puts the run back to Ready so a corrected invoice can be created.
"""
import csv
import io
from datetime import date
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.core.config import settings
from app.core.security import utcnow_iso
from app.db.database import Database
from app.dependencies import is_admin
from app.services import org_scope
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.invoice import InvoiceCreate, InvoiceDetail, InvoiceItemOut, InvoiceSummary, MarkPaid
from app.repositories import billing_repo, invoice_repo, project_repo
from app.services import billing_service


INCLUDED = "inc_"  # item kind prefix: part of the fixed-price breakup, not billed on top


def _item_description(i: dict) -> str:
    """Effort lines read as the bill code only. Invoices made earlier stored "<employee> - <bill code>": drop the name."""
    d = i["description"] or ""
    if str(i["kind"]).endswith("effort") and " - " in d:
        return d.split(" - ", 1)[1]
    return d


def _f(v) -> float:
    return float(v or 0)


def _d(v) -> date:
    return date.fromisoformat(str(v)[:10])


def _r2(v: float) -> float:
    return round(float(v) + 1e-9, 2)


def _row_for(db: Database, user: dict, invoice_id: str) -> dict:
    row = invoice_repo.get(db, invoice_id)
    if not row:
        raise NotFoundError("Invoice not found.")
    org_scope.ensure_project(user, project_repo.get_by_id(db, row["project_id"]) or {})
    if not is_admin(user) and row["project_manager_id"] != user["id"]:
        raise ForbiddenError("Only the project's manager can see its invoices.")
    return row


def _summary(row: dict) -> InvoiceSummary:
    return InvoiceSummary(
        id=row["id"], invoice_number=row["invoice_number"], project_id=row["project_id"], project_name=row["project_name"], project_code=row.get("project_code"),
        bill_to_name=row["bill_to_name"], issue_date=_d(row["issue_date"]), due_date=_d(row["due_date"]),
        currency=row["currency"], status=row["status"],
        overdue=row["status"] == "issued" and _d(row["due_date"]) < date.today(),
        total=_r2(_f(row["total"])), paid_at=_d(row["paid_at"]) if row["paid_at"] else None, created_at=row["created_at"],
    )


def _detail(db: Database, row: dict) -> InvoiceDetail:
    return InvoiceDetail(
        **_summary(row).model_dump(),
        run_id=row["run_id"], period_start=_d(row["period_start"]), period_end=_d(row["period_end"]),
        billing_model=row["billing_model"], issuer_name=row.get("organization_name") or row["issuer_name"], bill_to_address=row["bill_to_address"],
        tax_pct=_f(row["tax_pct"]), subtotal=_r2(_f(row["subtotal"])), tax_amount=_r2(_f(row["tax_amount"])),
        notes=row["notes"],
        items=[
            InvoiceItemOut(id=i["id"], kind=i["kind"], description=_item_description(i), quantity=_f(i["quantity"]),
                           unit=i["unit"], unit_price=_f(i["unit_price"]), amount=_f(i["amount"]))
            for i in invoice_repo.items(db, row["id"])
        ],
    )


def list_invoices(db: Database, user: dict, status: Optional[str] = None, project_id: Optional[str] = None) -> list[InvoiceSummary]:
    rows = invoice_repo.list_all(db, manager_id=None if is_admin(user) else user["id"], status=status, project_id=project_id, organization_id=org_scope.scope_of(user))
    return [_summary(r) for r in rows]


def get_invoice(db: Database, user: dict, invoice_id: str) -> InvoiceDetail:
    return _detail(db, _row_for(db, user, invoice_id))


def create_invoice(db: Database, user: dict, payload: InvoiceCreate) -> InvoiceDetail:
    run = billing_service._run_for(db, user, payload.run_id)  # also checks the caller manages the project
    if run["status"] != "ready":
        raise ConflictError("Mark the billing run Ready for invoicing before creating its invoice.")
    if invoice_repo.active_for_run(db, payload.run_id):
        raise ConflictError("This billing run already has an invoice.")
    if payload.due_date < payload.issue_date:
        raise ConflictError("The due date can't be before the issue date.")
    detail = billing_service.get_run(db, user, payload.run_id)
    project = project_repo.get_by_id(db, run["project_id"])

    def line_item(l, prefix: str = "") -> Optional[dict]:
        if l.kind == "effort":
            return dict(kind=prefix + "effort", description=str(l.bill_code or ""), quantity=l.hours or 0, unit="hrs",
                        unit_price=l.rate or 0, amount=l.amount)
        if l.kind == "expense":
            markup = f" (cost {l.cost:,.2f} + {l.markup_pct:g}% markup)" if l.markup_pct else ""
            return dict(kind=prefix + "expense", description=f"Expense: {l.description}{markup}", quantity=1, unit=None,
                        unit_price=l.amount, amount=l.amount)
        if l.kind == "adjustment":
            return dict(kind=(prefix + "adj") if prefix else "adjustment", description=f"Adjustment: {l.description}", quantity=1, unit=None,
                        unit_price=l.amount, amount=l.amount)
        if l.kind == "fixed":
            return dict(kind="fixed", description=l.description, quantity=1, unit=None, unit_price=l.amount, amount=l.amount)
        return None

    items: list[dict] = []
    if detail.billing_model == "fixed_price":
        # Billed: the fixed-price lines. The effort / expense / adjustment breakup is listed too, as "included"
        # items: visible on the invoice but covered by the fixed price, so not part of the subtotal.
        items = [i for i in (line_item(l) for l in detail.lines if l.kind == "fixed") if i]
        billed_count = len(items)
        items += [i for i in (line_item(l, INCLUDED) for l in detail.lines if l.kind != "fixed") if i]
    else:
        items = [i for i in (line_item(l) for l in detail.lines) if i]
        billed_count = len(items)
    if not billed_count:
        raise ConflictError("There is nothing to invoice in this billing run.")

    subtotal = _r2(sum(i["amount"] for i in items if not i["kind"].startswith(INCLUDED)))
    tax_amount = _r2(subtotal * payload.tax_pct / 100)
    number = invoice_repo.next_number(db, payload.issue_date.year)
    invoice_id = invoice_repo.create(
        db, number=number, run_id=payload.run_id, project_id=run["project_id"], project_name=run["project_name"],
        issuer_name=(project or {}).get("organization_name") or settings.APP_NAME,
        bill_to_name=payload.bill_to_name.strip(), bill_to_address=(payload.bill_to_address or "").strip() or None,
        issue=payload.issue_date, due=payload.due_date, currency=run["currency"], tax_pct=payload.tax_pct,
        subtotal=subtotal, tax_amount=tax_amount, total=_r2(subtotal + tax_amount),
        notes=(payload.notes or "").strip() or None, created_by=user["id"],
    )
    for n, i in enumerate(items):
        invoice_repo.add_item(db, invoice_id, sort_order=n, **i)
    now_run = {"status": "invoiced", "invoice_ref": number, "invoiced_at": utcnow_iso()}
    billing_repo.update_run(db, payload.run_id, now_run)
    db.commit()
    return get_invoice(db, user, invoice_id)


def mark_paid(db: Database, user: dict, invoice_id: str, payload: MarkPaid) -> InvoiceDetail:
    row = _row_for(db, user, invoice_id)
    if row["status"] != "issued":
        raise ConflictError("Only an issued invoice can be marked as paid.")
    invoice_repo.set_status(db, invoice_id, "paid", payload.paid_date or date.today())
    db.commit()
    return get_invoice(db, user, invoice_id)


def void_invoice(db: Database, user: dict, invoice_id: str) -> InvoiceDetail:
    row = _row_for(db, user, invoice_id)
    if row["status"] != "issued":
        raise ConflictError("Only an issued invoice can be voided." if row["status"] == "paid" else "This invoice is already void.")
    invoice_repo.set_status(db, invoice_id, "void")
    # The run goes back to Ready so a corrected invoice can be created.
    billing_repo.update_run(db, row["run_id"], {"status": "ready", "invoice_ref": None, "invoiced_at": None})
    db.commit()
    return get_invoice(db, user, invoice_id)


# ---- export ----------------------------------------------------------------------

_SYMBOL = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


_SECTIONS = (("effort", "Effort"), ("expense", "Expenses"), ("adjustment", "Discounts & adjustments"))


def _sections(d: InvoiceDetail) -> list[tuple[str, list]]:
    """Billed items grouped for display. Time & Material is grouped by kind; others are one untitled group."""
    billed = [i for i in d.items if not i.kind.startswith(INCLUDED)]
    if d.billing_model != "time_material":
        return [("", billed)]
    return [(title, [i for i in billed if i.kind == k]) for k, title in _SECTIONS if any(i.kind == k for i in billed)]


def _head_rows(d: InvoiceDetail) -> list[list]:
    return [["Invoice", d.invoice_number], ["Status", d.status.capitalize()], ["From", d.issuer_name or ""],
            ["Bill to", d.bill_to_name], ["Address", d.bill_to_address or ""], ["Project code", d.project_code or ""], ["Project", d.project_name],
            ["Billing period", f"{d.period_start.isoformat()} to {d.period_end.isoformat()}"],
            ["Issue date", d.issue_date.isoformat()], ["Due date", d.due_date.isoformat()], ["Currency", d.currency]]


def export_csv(d: InvoiceDetail) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in _head_rows(d):
        w.writerow(r)
    w.writerow([])
    w.writerow(["Description", "Quantity", "Unit", "Unit price", "Amount"])
    for title, group in _sections(d):
        if title:
            w.writerow([title])
        for i in group:
            w.writerow([i.description, i.quantity, i.unit or "", i.unit_price, i.amount])
        if title:
            w.writerow([f"{title} subtotal", "", "", "", round(sum(i.amount for i in group), 2)])
    included = [i for i in d.items if i.kind.startswith(INCLUDED)]
    if included:
        w.writerow([])
        w.writerow(["Included in the fixed price (not billed separately)", "Quantity", "Unit", "Unit price", "Amount"])
        for i in included:
            w.writerow([i.description, i.quantity, i.unit or "", i.unit_price, i.amount])
    w.writerow([])
    w.writerow(["Subtotal", "", "", "", d.subtotal])
    w.writerow([f"Tax ({d.tax_pct:g}%)", "", "", "", d.tax_amount])
    w.writerow(["Total", "", "", "", d.total])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def export_xlsx(d: InvoiceDetail) -> bytes:
    sym = _SYMBOL.get(d.currency, d.currency + " ")
    money = f'"{sym}"#,##0.00;[Red]-"{sym}"#,##0.00'
    navy, brass, paper = "7F5923", "7F5923", "F4F4EE"
    side = Side(style="thin", color="D9D9D0")
    wb = Workbook()
    ws = wb.active
    ws.title = "Invoice"
    ws.sheet_view.showGridLines = False
    for col, width in zip("ABCDE", (52, 12, 10, 16, 18)):
        ws.column_dimensions[col].width = width
    ws.merge_cells("A1:E1")
    ws["A1"] = f"INVOICE {d.invoice_number}"
    ws["A1"].font = Font(bold=True, size=16, color="FFFFFF")
    ws["A1"].alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 30
    for col in "ABCDE":
        ws[f"{col}1"].fill = PatternFill("solid", fgColor=navy)
    row = 3
    for label, value in _head_rows(d)[1:]:
        ws.cell(row=row, column=1, value=label).font = Font(color="6B7280")
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=5)
        c = ws.cell(row=row, column=2, value=value)
        c.font = Font(bold=True)
        c.alignment = Alignment(horizontal="left", wrap_text=True)
        row += 1
    row += 1
    for i, label in enumerate(["Description", "Qty", "Unit", "Unit price", "Amount"], start=1):
        c = ws.cell(row=row, column=i, value=label)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=navy)
        c.alignment = Alignment(horizontal="left" if i == 1 else "right")
    row += 1
    included = [i for i in d.items if i.kind.startswith(INCLUDED)]
    n = 0
    for title, group in _sections(d):
        if title:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
            c = ws.cell(row=row, column=1, value=title.upper())
            c.font = Font(bold=True, color=navy, size=10)
            for col in range(1, 6):
                ws.cell(row=row, column=col).fill = PatternFill("solid", fgColor=paper)
            row += 1
        for it in group:
            vals = [it.description, it.quantity, it.unit or "", it.unit_price, it.amount]
            for i, v in enumerate(vals, start=1):
                c = ws.cell(row=row, column=i, value=v)
                c.border = Border(bottom=side)
                c.alignment = Alignment(horizontal="left" if i == 1 else "right", wrap_text=(i == 1), vertical="top")
                if i in (4, 5):
                    c.number_format = money
                if i == 2:
                    c.number_format = "#,##0.00"
                if n % 2:
                    c.fill = PatternFill("solid", fgColor="FAFAF6")
            n += 1
            row += 1
        if title:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
            c = ws.cell(row=row, column=1, value=f"{title} subtotal")
            c.font = Font(bold=True)
            c.alignment = Alignment(horizontal="right")
            c = ws.cell(row=row, column=5, value=round(sum(i.amount for i in group), 2))
            c.font = Font(bold=True)
            c.number_format = money
            row += 1
    row += 1
    for label, value, bold in (("Subtotal", d.subtotal, False), (f"Tax ({d.tax_pct:g}%)", d.tax_amount, False)):
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
        ws.cell(row=row, column=1, value=label).alignment = Alignment(horizontal="right")
        c = ws.cell(row=row, column=5, value=value)
        c.number_format = money
        row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
    ws.row_dimensions[row].height = 26
    for col in range(1, 6):
        c = ws.cell(row=row, column=col)
        c.fill = PatternFill("solid", fgColor=navy)
        c.font = Font(bold=True, size=13, color="FFFFFF")
        c.alignment = Alignment(horizontal="right" if col in (1, 5) else "left", vertical="center")
    ws.cell(row=row, column=1, value="TOTAL DUE")
    ws.cell(row=row, column=5, value=d.total).number_format = money
    row += 2
    if included:
        for i, label in enumerate(["Included in the fixed price (not billed separately)", "Qty", "Unit", "Unit price", "Amount"], start=1):
            c = ws.cell(row=row, column=i, value=label)
            c.font = Font(bold=True, color=navy)
            c.fill = PatternFill("solid", fgColor=paper)
            c.alignment = Alignment(horizontal="left" if i == 1 else "right")
        row += 1
        for it in included:
            for i, v in enumerate([it.description, it.quantity, it.unit or "", it.unit_price, it.amount], start=1):
                c = ws.cell(row=row, column=i, value=v)
                c.font = Font(color="6B7280")
                c.border = Border(bottom=side)
                c.alignment = Alignment(horizontal="left" if i == 1 else "right", wrap_text=(i == 1), vertical="top")
                if i in (4, 5):
                    c.number_format = money
                if i == 2:
                    c.number_format = "#,##0.00"
            row += 1
        row += 1
    if d.notes:
        ws.cell(row=row, column=1, value="Notes").font = Font(bold=True, color=brass)
        ws.merge_cells(start_row=row + 1, start_column=1, end_row=row + 1, end_column=5)
        ws.cell(row=row + 1, column=1, value=d.notes).alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row + 1].height = 15 * max(2, d.notes.count("\n") + 1)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

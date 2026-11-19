"""Billing.

A *billing run* is an invoice draft for one project and period. Its lines are:
  * effort     - approved hours at the project's rates (the rate snapshotted on
                 each employee's project assignment, billable bill codes only),
  * fixed      - the Fixed Price amount for this run (Fixed Price projects),
  * expense    - an extra cost item (cost + optional markup %),
  * adjustment - a signed amount (negative = discount).
On a Time & Material project the effort lines are billed. On a Fixed Price
project they are kept for reference (effort vs. price) and only the fixed line
is billed. A run is reviewed as a draft, marked Ready, exported (CSV / Excel)
for the invoicing system, then marked Invoiced. Ready/Invoiced runs are locked.
"""
import csv
import io
from datetime import date
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.core.security import utcnow_iso
from app.db.database import Database
from app.dependencies import is_admin
from app.services import org_scope
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.billing import (
    BillingProjectOut, BillingSettingsIn, LineIn, LineOut, RunCreate, RunDetail, RunSummary,
    RunTotals, RunUpdate, RunWarnings, FixedFinancials,
)
from app.repositories import billing_repo, project_repo


def _f(v) -> float:
    return float(v or 0)


def _d(v) -> date:
    return date.fromisoformat(str(v)[:10])


def _r2(v: float) -> float:
    return round(float(v) + 1e-9, 2)


# ---- access -------------------------------------------------------------------

def _project_for(db: Database, user: dict, project_id: str) -> dict:
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(user, project)
    if not is_admin(user) and project.get("manager_id") != user["id"]:
        raise ForbiddenError("Only the project's manager can bill it.")
    return project


def _run_for(db: Database, user: dict, run_id: str) -> dict:
    run = billing_repo.get_run(db, run_id)
    if not run:
        raise NotFoundError("Billing run not found.")
    org_scope.ensure_project(user, project_repo.get_by_id(db, run["project_id"]) or {})
    if not is_admin(user) and run["project_manager_id"] != user["id"]:
        raise ForbiddenError("Only the project's manager can bill it.")
    return run


def _editable(run: dict) -> None:
    if run["status"] != "draft":
        raise ConflictError("This billing run is locked. Reopen it to make changes." if run["status"] == "ready"
                            else "This billing run has been invoiced and can't be changed.")


# ---- project billing settings -------------------------------------------------

def list_projects(db: Database, user: dict) -> list[BillingProjectOut]:
    rows = billing_repo.list_projects(db, manager_id=None if is_admin(user) else user["id"], organization_id=org_scope.scope_of(user))
    return [
        BillingProjectOut(
            project_id=r["project_id"], project_name=r["project_name"], client_name=r["client_name"], status=r["status"],
            manager_name=r["manager_name"], billing_model=r["billing_model"],
            fixed_price=None if r["fixed_price"] is None else _f(r["fixed_price"]),
            budgeted_cost=None if r["budgeted_cost"] is None else _f(r["budgeted_cost"]), currency=r["currency"],
            billed_to_date=billing_repo.billed_to_date(db, r["project_id"]),
        )
        for r in rows
    ]


def save_settings(db: Database, user: dict, project_id: str, payload: BillingSettingsIn) -> BillingProjectOut:
    _project_for(db, user, project_id)
    if payload.billing_model == "fixed_price" and not payload.fixed_price:
        raise ConflictError("Enter the fixed price for this project.")
    billing_repo.save_settings(
        db, project_id, payload.billing_model,
        payload.fixed_price if payload.billing_model == "fixed_price" else None,
        payload.budgeted_cost if payload.billing_model == "fixed_price" else None, billing_repo.org_currency(db, project_id),
    )
    db.commit()
    return next(p for p in list_projects(db, user) if p.project_id == project_id)


# ---- effort calculation --------------------------------------------------------

def compute_effort(db: Database, project_id: str, start: date, end: date) -> tuple[list[dict], RunWarnings]:
    """Approved hours in the period grouped by employee / bill code / rate, plus what couldn't be billed."""
    assignments: dict[str, list[dict]] = {}
    for a in billing_repo.project_assignments(db, project_id):
        assignments.setdefault(a["user_id"], []).append(a)

    groups: dict[tuple, dict] = {}
    pending = unrated = non_billable = 0.0
    for e in billing_repo.entries_in_period(db, project_id, start, end):
        hours = _f(e["hours"])
        if e["status"] == "submitted":
            pending += hours
            continue
        if e["status"] != "approved":
            continue
        day = str(e["entry_date"])[:10]
        covering = [a for a in assignments.get(e["user_id"], []) if str(a["start_date"])[:10] <= day <= str(a["end_date"])[:10]]
        if not covering:
            unrated += hours
            continue
        a = max(covering, key=lambda x: str(x["start_date"]))
        if a["bill_type"] == "non_billable":
            non_billable += hours
            continue
        code, rate = a["bill_code"], _f(a["bill_rate"])
        if e.get("is_overtime") and a.get("ot_percent") is not None:  # overtime: same code, base rate x overtime %
            code, rate = f"{code}{OT_SUFFIX}", _r2(rate * _f(a["ot_percent"]) / 100)
        key = (e["user_id"], code, rate)
        g = groups.setdefault(key, {"user_id": e["user_id"], "user_name": e["user_name"], "bill_code": code,
                                    "rate": rate, "hours": 0.0})
        g["hours"] += hours
    lines = []
    for g in sorted(groups.values(), key=lambda x: (x["user_name"].lower(), x["bill_code"])):
        g["hours"] = _r2(g["hours"])
        g["amount"] = _r2(g["hours"] * g["rate"])
        lines.append(g)
    return lines, RunWarnings(pending_hours=_r2(pending), unrated_hours=_r2(unrated), non_billable_hours=_r2(non_billable))


def _store_effort(db: Database, run_id: str, lines: list[dict], period_end: date) -> None:
    for i, g in enumerate(lines):
        billing_repo.add_line(
            db, run_id, kind="effort", description=f"{g['user_name']} - {g['bill_code']}", amount=g["amount"],
            sort_order=i, user_id=g["user_id"], user_name=g["user_name"], bill_code=g["bill_code"],
            hours=g["hours"], rate=g["rate"],
        )


def _refresh_effort(db: Database, run: dict) -> RunWarnings:
    """Keep a DRAFT run's effort lines in step with the timesheets (approvals, edited hours, new assignments).
    Only rewrites when something actually changed. Ready / invoiced runs are locked snapshots."""
    start, end = _d(run["period_start"]), _d(run["period_end"])
    lines, warnings = compute_effort(db, run["project_id"], start, end)
    if run["status"] != "draft":
        return warnings
    org_cur = billing_repo.org_currency(db, run["project_id"])
    if run.get("currency") != org_cur:  # Org Settings currency changed since this draft was made
        billing_repo.update_run(db, run["id"], {"currency": org_cur})
        db.commit()
    current = [
        (l["user_id"], l["bill_code"], _f(l["hours"]), _f(l["rate"]))
        for l in billing_repo.list_lines(db, run["id"]) if l["kind"] == "effort"
    ]
    fresh = [(g["user_id"], g["bill_code"], g["hours"], g["rate"]) for g in lines]
    if sorted(current, key=str) != sorted(fresh, key=str):
        billing_repo.delete_effort_lines(db, run["id"])
        _store_effort(db, run["id"], lines, end)
        db.commit()
    return warnings


# ---- runs ---------------------------------------------------------------------

def create_run(db: Database, user: dict, payload: RunCreate) -> RunDetail:
    project = _project_for(db, user, payload.project_id)
    if payload.period_end < payload.period_start:
        raise ConflictError("The period's end date can't be before its start date.")
    if billing_repo.has_overlap(db, project["id"], payload.period_start, payload.period_end):
        raise ConflictError("This project already has a billing run that overlaps that period.")
    settings = billing_repo.get_settings(db, project["id"])
    model, currency = settings["billing_model"], settings["currency"]
    run_id = billing_repo.create_run(
        db, project_id=project["id"], start=payload.period_start, end=payload.period_end, model=model,
        currency=currency, notes=payload.notes, created_by=user["id"],
    )
    lines, _ = compute_effort(db, project["id"], payload.period_start, payload.period_end)
    _store_effort(db, run_id, lines, payload.period_end)
    if model == "fixed_price":
        remaining = max(0.0, _f(settings["fixed_price"]) - billing_repo.fixed_billed_elsewhere(db, project["id"], run_id))
        billing_repo.add_line(db, run_id, kind="fixed", description="Fixed price instalment", amount=_r2(remaining), sort_order=1000)
    db.commit()
    return get_run(db, user, run_id)


def regenerate_effort(db: Database, user: dict, run_id: str) -> RunDetail:
    run = _run_for(db, user, run_id)
    _editable(run)
    _refresh_effort(db, run)
    return get_run(db, user, run_id)


def _summary(row: dict) -> RunSummary:
    return RunSummary(
        id=row["id"], project_id=row["project_id"], project_name=row["project_name"], client_name=row["client_name"],
        period_start=_d(row["period_start"]), period_end=_d(row["period_end"]), billing_model=row["billing_model"],
        currency=row["currency"], status=row["status"], invoice_ref=row["invoice_ref"], total=_r2(_f(row["total"])),
        created_at=row["created_at"],
    )


def list_runs(db: Database, user: dict, project_id: Optional[str] = None) -> list[RunSummary]:
    manager_id = None if is_admin(user) else user["id"]
    org = org_scope.scope_of(user)
    rows = billing_repo.list_runs(db, manager_id=manager_id, project_id=project_id, organization_id=org)
    if any(r["status"] == "draft" for r in rows):
        for r in rows:
            if r["status"] == "draft":
                _refresh_effort(db, r)
        rows = billing_repo.list_runs(db, manager_id=manager_id, project_id=project_id, organization_id=org)
    return [_summary(r) for r in rows]


OT_SUFFIX = " (OT)"


def _is_ot_line(l: dict) -> bool:
    return str(l.get("bill_code") or "").endswith(OT_SUFFIX)


def _totals(run: dict, lines: list[dict]) -> RunTotals:
    by = lambda k: _r2(sum(_f(l["amount"]) for l in lines if l["kind"] == k))  # noqa: E731
    effort = by("effort")
    billed = effort if run["billing_model"] == "time_material" else 0.0
    fixed, exp, adj = by("fixed"), by("expense"), by("adjustment")
    # Fixed Price: the invoice is the fixed price. Effort and extra costs are costs the price has to cover.
    total = _r2(billed + exp + adj) if run["billing_model"] == "time_material" else _r2(fixed)
    ot = [l for l in lines if l["kind"] == "effort" and _is_ot_line(l)]
    return RunTotals(effort_value=effort, effort_billed=billed, fixed=fixed, expenses=exp, adjustments=adj, total=total,
                     overtime_hours=_r2(sum(_f(l["hours"]) for l in ot)), overtime_amount=_r2(sum(_f(l["amount"]) for l in ot)))


def _financials(db: Database, run: dict, settings: dict) -> Optional[FixedFinancials]:
    """Fixed Price metrics to date: contract value, budget, actual cost, variance, profit/loss, margin."""
    if run["billing_model"] != "fixed_price":
        return None
    for r in billing_repo.list_runs(db, manager_id=None, project_id=run["project_id"]):
        if r["status"] == "draft" and _d(r["period_end"]) <= _d(run["period_end"]):
            _refresh_effort(db, r)
    by = billing_repo.totals_by_kind_through(db, run["project_id"], _d(run["period_end"]))
    contract = _f(settings["fixed_price"])
    budget = None if settings.get("budgeted_cost") is None else _f(settings["budgeted_cost"])
    effort = _r2(by.get("effort", 0))
    extra = _r2(by.get("expense", 0) + by.get("adjustment", 0))
    actual = _r2(effort + extra)
    return FixedFinancials(
        contract_value=contract, budgeted_cost=budget, actual_effort_cost=effort, actual_extra_cost=extra,
        actual_cost=actual, cost_variance=None if budget is None else _r2(budget - actual),
        profit_loss=_r2(contract - actual), margin_pct=round((contract - actual) / contract * 100, 2) if contract else None,
        billed_to_date=_r2(by.get("fixed", 0)),
    )


def get_run(db: Database, user: dict, run_id: str) -> RunDetail:
    run = _run_for(db, user, run_id)
    warnings = RunWarnings(pending_hours=0, unrated_hours=0, non_billable_hours=0)
    if run["status"] == "draft":
        # A draft always reflects the current approved timesheets.
        warnings = _refresh_effort(db, run)
        run = _run_for(db, user, run_id)
    lines = billing_repo.list_lines(db, run_id)
    settings = billing_repo.get_settings(db, run["project_id"])
    return RunDetail(
        **_summary(run).model_dump(),
        notes=run["notes"],
        lines=[
            LineOut(
                id=l["id"], kind=l["kind"], description=l["description"],
                line_date=_d(l["line_date"]) if l["line_date"] else None, user_name=l["user_name"], bill_code=l["bill_code"],
                hours=None if l["hours"] is None else _f(l["hours"]), rate=None if l["rate"] is None else _f(l["rate"]),
                cost=None if l["cost"] is None else _f(l["cost"]),
                markup_pct=None if l["markup_pct"] is None else _f(l["markup_pct"]), amount=_f(l["amount"]),
                is_overtime=l["kind"] == "effort" and _is_ot_line(l),
            )
            for l in lines
        ],
        totals=_totals(run, lines),
        warnings=warnings,
        fixed_price=None if settings["fixed_price"] is None else _f(settings["fixed_price"]),
        fixed_billed_elsewhere=billing_repo.fixed_billed_elsewhere(db, run["project_id"], run_id),
        financials=_financials(db, run, settings),
        invoice_id=(billing_repo.invoice_for_run(db, run_id) or {}).get("id"),
    )


def update_run(db: Database, user: dict, run_id: str, payload: RunUpdate) -> RunDetail:
    run = _run_for(db, user, run_id)
    fields: dict = {}
    if "notes" in payload.model_fields_set:
        _editable(run)
        fields["notes"] = (payload.notes or "").strip() or None
    if "invoice_ref" in payload.model_fields_set:
        if run["status"] == "draft":
            raise ConflictError("Mark the run Ready before adding an invoice reference.")
        fields["invoice_ref"] = (payload.invoice_ref or "").strip() or None
    billing_repo.update_run(db, run_id, fields)
    db.commit()
    return get_run(db, user, run_id)


def set_status(db: Database, user: dict, run_id: str, target: str) -> RunDetail:
    run = _run_for(db, user, run_id)
    now = utcnow_iso()
    cur = run["status"]
    if target == "ready" and cur == "draft":
        totals = _totals(run, billing_repo.list_lines(db, run_id))
        if totals.total == 0:
            raise ConflictError("There is nothing to bill in this run yet.")
        billing_repo.update_run(db, run_id, {"status": "ready", "ready_at": now})
    elif target == "draft" and cur == "ready":
        billing_repo.update_run(db, run_id, {"status": "draft", "ready_at": None})
    elif target == "invoiced":
        raise ConflictError("Create an invoice from this billing run instead.")
    else:
        raise ConflictError(f"A {cur} billing run can't be moved to {target}.")
    db.commit()
    return get_run(db, user, run_id)


def delete_run(db: Database, user: dict, run_id: str) -> None:
    run = _run_for(db, user, run_id)
    if run["status"] != "draft":
        raise ConflictError("Only a draft billing run can be deleted.")
    billing_repo.delete_run(db, run_id)
    db.commit()


# ---- extra cost items ------------------------------------------------------------

def _line_values(payload: LineIn) -> tuple[float, Optional[float], Optional[float]]:
    """(amount, cost, markup) for a line."""
    if payload.kind == "expense":
        if payload.cost is None:
            raise ConflictError("Enter the cost of the item.")
        markup = payload.markup_pct or 0
        return _r2(payload.cost * (1 + markup / 100)), payload.cost, markup
    if payload.amount is None:
        raise ConflictError("Enter the amount.")
    return _r2(payload.amount), None, None


def add_line(db: Database, user: dict, run_id: str, payload: LineIn) -> RunDetail:
    run = _run_for(db, user, run_id)
    _editable(run)
    if payload.kind == "fixed" and run["billing_model"] != "fixed_price":
        raise ConflictError("Fixed-price lines only apply to Fixed Price projects.")
    amount, cost, markup = _line_values(payload)
    order = {"fixed": 1000, "expense": 2000, "adjustment": 3000}[payload.kind]
    billing_repo.add_line(
        db, run_id, kind=payload.kind, description=payload.description.strip(), amount=amount, sort_order=order,
        line_date=payload.line_date, cost=cost, markup_pct=markup,
    )
    db.commit()
    return get_run(db, user, run_id)


def _line_for(db: Database, user: dict, run_id: str, line_id: str) -> tuple[dict, dict]:
    run = _run_for(db, user, run_id)
    _editable(run)
    line = billing_repo.get_line(db, line_id)
    if not line or line["run_id"] != run_id:
        raise NotFoundError("Line not found.")
    if line["kind"] == "effort":
        raise ConflictError("Effort lines come from approved timesheets and can't be edited. Use Recalculate instead.")
    return run, line


def update_line(db: Database, user: dict, run_id: str, line_id: str, payload: LineIn) -> RunDetail:
    _, line = _line_for(db, user, run_id, line_id)
    if payload.kind != line["kind"]:
        raise ConflictError("A line's type can't be changed. Remove it and add a new one.")
    amount, cost, markup = _line_values(payload)
    billing_repo.update_line(db, line_id, description=payload.description.strip(), line_date=payload.line_date,
                             cost=cost, markup_pct=markup, amount=amount)
    db.commit()
    return get_run(db, user, run_id)


def delete_line(db: Database, user: dict, run_id: str, line_id: str) -> RunDetail:
    _line_for(db, user, run_id, line_id)
    billing_repo.delete_line(db, line_id)
    db.commit()
    return get_run(db, user, run_id)


# ---- export ------------------------------------------------------------------------

_KIND = {"effort": "Effort", "fixed": "Fixed price", "expense": "Expense", "adjustment": "Adjustment"}
_HEAD = ["Type", "Description", "Employee", "Bill code", "Date", "Hours", "Rate", "Cost", "Markup %", "Amount"]


def _rows(detail: RunDetail) -> list[list]:
    out = []
    for l in detail.lines:
        billed = l.kind == "fixed" if detail.billing_model == "fixed_price" else True
        out.append([
            _KIND[l.kind] + ("" if billed else " (cost covered by the fixed price)"), l.description, l.user_name or "", l.bill_code or "",
            l.line_date.isoformat() if l.line_date else "", "" if l.hours is None else l.hours,
            "" if l.rate is None else l.rate, "" if l.cost is None else l.cost,
            "" if l.markup_pct is None else l.markup_pct, l.amount if billed else 0,
        ])
    return out


def _summary_rows(d: RunDetail) -> list[list]:
    t = d.totals
    rows = [["Project", d.project_name], ["Client", d.client_name or ""],
            ["Period", f"{d.period_start.isoformat()} to {d.period_end.isoformat()}"],
            ["Billing model", "Fixed Price" if d.billing_model == "fixed_price" else "Time & Material"],
            ["Currency", d.currency], ["Status", d.status.capitalize()], ["Invoice reference", d.invoice_ref or ""]]
    if t.overtime_hours > 0:
        rows.append(["Overtime hours (included in effort)", t.overtime_hours])
        rows.append(["Overtime amount (included in effort)", t.overtime_amount])
    if d.billing_model == "time_material":
        rows.append(["Effort (approved hours x rates)", t.effort_billed])
    else:
        f = d.financials
        rows.append(["Fixed price billed on this run", t.fixed])
        if f:
            rows += [
                ["Contract value", f.contract_value],
                ["Budgeted cost", "" if f.budgeted_cost is None else f.budgeted_cost],
                ["Actual cost to date (effort + extra costs)", f.actual_cost],
                ["Cost variance (budgeted - actual)", "" if f.cost_variance is None else f.cost_variance],
                ["Project profit / loss (contract value - actual cost)", f.profit_loss],
                ["Profit margin %", "" if f.margin_pct is None else f.margin_pct],
            ]
        rows.append(["This run - effort cost (covered by the fixed price)", t.effort_value])
        rows.append(["This run - extra costs (covered by the fixed price)", _r2(t.expenses + t.adjustments)])
        rows.append(["Total to invoice", t.total])
        return rows
    rows += [["Expenses", t.expenses], ["Adjustments", t.adjustments], ["Total to invoice", t.total]]
    return rows


def export_csv(detail: RunDetail) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in _summary_rows(detail):
        w.writerow(r)
    w.writerow([])
    w.writerow(_HEAD)
    for r in _rows(detail):
        w.writerow(r)
    return ("﻿" + buf.getvalue()).encode("utf-8")


_NAVY, _BRASS, _PAPER, _LINE = "7F5923", "7F5923", "F4F4EE", "D9D9D0"
_GREEN, _RED, _GREY = "2F7D4F", "A6382A", "6B7280"
_SYMBOL = {"INR": "\u20b9", "USD": "$", "EUR": "\u20ac", "GBP": "\u00a3"}


def export_xlsx(detail: RunDetail) -> bytes:
    """A formatted workbook: a readable 'Billing' sheet (sections, subtotals, financials, total)
    plus a flat 'Line items' sheet for import into an invoicing system."""
    d = detail
    sym = _SYMBOL.get(d.currency, d.currency + " ")
    money = f'"{sym}"#,##0.00;[Red]-"{sym}"#,##0.00'
    plain = "#,##0.00"
    fixed = d.billing_model == "fixed_price"
    side = Side(style="thin", color=_LINE)
    thick = Side(style="medium", color=_NAVY)

    wb = Workbook()
    ws = wb.active
    ws.title = "Billing"
    ws.sheet_view.showGridLines = False
    for col, width in zip("ABCDE", (38, 18, 14, 16, 18)):
        ws.column_dimensions[col].width = width

    def merge(row, c1="A", c2="E"):
        ws.merge_cells(f"{c1}{row}:{c2}{row}")

    row = 1
    ws.row_dimensions[1].height = 30
    merge(1)
    c = ws["A1"]
    c.value = f"Billing - {d.project_name}"
    c.font = Font(bold=True, size=16, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor=_NAVY)
    c.alignment = Alignment(vertical="center", indent=1)
    for col in "BCDE":
        ws[f"{col}1"].fill = PatternFill("solid", fgColor=_NAVY)
    row = 3
    meta = [
        ("Client", d.client_name or "-"),
        ("Period", f"{d.period_start.strftime('%d %b %Y')} to {d.period_end.strftime('%d %b %Y')}"),
        ("Billing model", "Fixed Price" if fixed else "Time & Material"),
        ("Currency", d.currency),
        ("Status", d.status.capitalize()),
        ("Invoice reference", d.invoice_ref or "-"),
        ("Exported on", date.today().strftime("%d %b %Y")),
    ]
    for label, value in meta:
        ws.cell(row=row, column=1, value=label).font = Font(color=_GREY)
        merge(row, "B", "E")
        cell = ws.cell(row=row, column=2, value=value)
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="left")
        row += 1
    if d.notes:
        ws.cell(row=row, column=1, value="Notes").font = Font(color=_GREY)
        merge(row, "B", "E")
        ws.cell(row=row, column=2, value=d.notes).alignment = Alignment(wrap_text=True, vertical="top")
        row += 1
    row += 1

    def section(title, note=None):
        nonlocal row
        merge(row)
        cell = ws.cell(row=row, column=1, value=title + (f"  -  {note}" if note else ""))
        cell.font = Font(bold=True, size=12, color=_BRASS)
        cell.border = Border(bottom=Side(style="medium", color=_BRASS))
        for col in range(2, 6):
            ws.cell(row=row, column=col).border = Border(bottom=Side(style="medium", color=_BRASS))
        row += 1

    def header(labels):
        nonlocal row
        for i, label in enumerate(labels, start=1):
            cell = ws.cell(row=row, column=i, value=label)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=_NAVY)
            cell.alignment = Alignment(horizontal="left" if i == 1 or label == "Meaning" else "right", vertical="center")
        row += 1

    def line(values, formats, zebra):
        nonlocal row
        for i, (v, f) in enumerate(zip(values, formats), start=1):
            cell = ws.cell(row=row, column=i, value=v)
            if f:
                cell.number_format = f
            cell.alignment = Alignment(horizontal="left" if i == 1 else "right", vertical="top", wrap_text=(i == 1))
            cell.border = Border(bottom=side)
            if zebra:
                cell.fill = PatternFill("solid", fgColor="FAFAF6")
        row += 1

    def subtotal(label, values, formats):
        nonlocal row
        for i, (v, f) in enumerate(zip([label] + values, [None] + formats), start=1):
            cell = ws.cell(row=row, column=i, value=v)
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor=_PAPER)
            cell.border = Border(top=thick)
            cell.alignment = Alignment(horizontal="left" if i == 1 else "right")
            if f:
                cell.number_format = f
        row += 2

    def empty(text):
        nonlocal row
        merge(row)
        ws.cell(row=row, column=1, value=text).font = Font(italic=True, color=_GREY)
        row += 2

    # --- Effort
    effort = [l for l in d.lines if l.kind == "effort"]
    section("Timesheet effort", "reference only - covered by the fixed price" if fixed else "approved hours x project rates")
    if effort:
        header(["Employee", "Bill code", "Hours", "Rate", "Amount"])
        for i, l in enumerate(effort):
            line([l.user_name, l.bill_code, l.hours, l.rate, l.amount], [None, None, plain, money, money], i % 2)
        subtotal("Subtotal - Effort cost", [None, round(sum(l.hours or 0 for l in effort), 2), None, d.totals.effort_value], [None, plain, None, money])
        if d.totals.overtime_hours > 0:
            row -= 1
            subtotal("  of which overtime", [None, d.totals.overtime_hours, None, d.totals.overtime_amount], [None, plain, None, money])
    else:
        empty("No approved billable hours in this period.")

    # --- Extra costs
    extras = [l for l in d.lines if l.kind in ("expense", "adjustment")]
    section("Extra costs", "expenses and adjustments")
    if extras:
        header(["Description", "Date", "Cost", "Markup %", "Amount"])
        for i, l in enumerate(extras):
            label = ("Expense: " if l.kind == "expense" else "Adjustment: ") + l.description
            line([label, l.line_date.strftime("%d %b %Y") if l.line_date else "", l.cost, l.markup_pct, l.amount], [None, None, money, plain, money], i % 2)
        subtotal("Subtotal - Extra costs", [None, None, None, _r2(d.totals.expenses + d.totals.adjustments)], [None, None, None, money])
    else:
        empty("No extra cost items.")

    # --- Fixed price lines
    if fixed:
        fl = [l for l in d.lines if l.kind == "fixed"]
        section("Fixed price", "billed on this run")
        if fl:
            header(["Description", "", "", "", "Amount"])
            for i, l in enumerate(fl):
                line([l.description, None, None, None, l.amount], [None, None, None, None, money], i % 2)
            subtotal("Subtotal - Fixed price", [None, None, None, d.totals.fixed], [None, None, None, money])
        else:
            empty("No fixed price line.")

    # --- Project financials
    f = d.financials
    if fixed and f:
        section("Project financials", "to date, through this run")
        header(["Metric", "Meaning", "", "", "Value"])
        rows = [
            ("Contract value", "Agreed revenue from the client", f.contract_value, money),
            ("Budgeted cost", "Planned expenditure for delivering the project", f.budgeted_cost, money),
            ("Actual cost", "Total expenses incurred to date (effort + extra costs)", f.actual_cost, money),
            ("Cost variance", "Budgeted cost - Actual cost (negative = over budget)", f.cost_variance, money),
            ("Project profit / loss", "Contract value - Actual cost", f.profit_loss, money),
            ("Profit margin %", "(Contract value - Actual cost) / Contract value x 100", None if f.margin_pct is None else f.margin_pct / 100, "0.0%;[Red]-0.0%"),
        ]
        for i, (metric, meaning, value, fmt) in enumerate(rows):
            merge(row, "B", "D")
            ws.cell(row=row, column=1, value=metric).font = Font(bold=True)
            m = ws.cell(row=row, column=2, value=meaning)
            m.font = Font(color=_GREY)
            cell = ws.cell(row=row, column=5, value="Not set" if value is None else value)
            cell.number_format = fmt
            cell.font = Font(bold=True, color=(_RED if isinstance(value, (int, float)) and value < 0 else _GREEN) if metric in ("Cost variance", "Project profit / loss", "Profit margin %") and value is not None else "000000")
            cell.alignment = Alignment(horizontal="right")
            for col in range(1, 6):
                ws.cell(row=row, column=col).border = Border(bottom=side)
            row += 1
        row += 1

    # --- Summary
    section("Summary")
    def summary_row(label, value, bold=False):
        nonlocal row
        merge(row, "A", "D")
        a = ws.cell(row=row, column=1, value=label)
        b = ws.cell(row=row, column=5, value=value)
        b.number_format = money
        b.alignment = Alignment(horizontal="right")
        if bold:
            a.font = b.font = Font(bold=True)
        row += 1
    if fixed:
        summary_row("Effort cost (this run)", d.totals.effort_value)
        summary_row("Extra costs (this run)", _r2(d.totals.expenses + d.totals.adjustments))
        summary_row("Actual cost of this run", _r2(d.totals.effort_value + d.totals.expenses + d.totals.adjustments), bold=True)
        summary_row("Fixed price billed on this run", d.totals.fixed)
    else:
        summary_row("Timesheet effort", d.totals.effort_billed)
        summary_row("Expenses", d.totals.expenses)
        summary_row("Adjustments", d.totals.adjustments)
    merge(row, "A", "D")
    ws.row_dimensions[row].height = 26
    for col in range(1, 6):
        cell = ws.cell(row=row, column=col)
        cell.fill = PatternFill("solid", fgColor=_NAVY)
        cell.font = Font(bold=True, size=13, color="FFFFFF")
        cell.alignment = Alignment(vertical="center", horizontal="right" if col == 5 else "left", indent=1 if col == 1 else 0)
    ws.cell(row=row, column=1, value="TOTAL TO INVOICE")
    ws.cell(row=row, column=5, value=d.totals.total).number_format = money
    row += 1
    if fixed:
        merge(row, "A", "E")
        ws.cell(row=row, column=1, value="Total to invoice = the fixed price billed on this run. Costs are covered by the fixed price.").font = Font(italic=True, color=_GREY, size=9)

    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True

    # --- Flat sheet for import
    flat = wb.create_sheet("Line items")
    flat.append(_HEAD)
    for cell in flat[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=_NAVY)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for r in _rows(d):
        flat.append(r)
    for rr in flat.iter_rows(min_row=2, min_col=6, max_col=10):
        for i, cell in enumerate(rr):
            cell.number_format = plain
            cell.alignment = Alignment(horizontal="right")
    flat.freeze_panes = "A2"
    flat.auto_filter.ref = f"A1:J{flat.max_row}"
    for col, width in zip("ABCDEFGHIJ", (34, 40, 24, 16, 13, 10, 14, 14, 11, 16)):
        flat.column_dimensions[col].width = width

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

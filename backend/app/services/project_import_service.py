"""Bulk project import from an .xlsx template.

The workbook has a "Projects" sheet (one row per project) and an optional
"Bill codes" sheet (one row per bill code / role / rate, tied to a project by name).

Rules:
  * A project is created whenever its own details are valid, even if the file has no
    bill-code rows at all or some of them are wrong. Bad bill-code rows are skipped and
    reported as warnings on that project; they never block the project.
  * A bad project row (missing/duplicate name, missing Start/End Date, unknown organization or manager, bad dates...)
    is reported per row; the other rows are still imported.
  * Files (.xlsx / .csv) are imported in strict mode: Start Date and End Date are required, names may only use
    letters, numbers, spaces and . & _ - , and scripts / HTML are refused anywhere. Connector imports are not
    strict (their data comes from another system), but scripts / HTML are still refused.
  * Project names must be unique (case-insensitive), within the file and against existing projects.
"""
from datetime import date, datetime
from io import BytesIO
from typing import Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from app.db.database import Database
from app.dependencies import is_superuser
from app.gateway import input_guard
from app.gateway.errors import AppError
from app.models.project import ProjectBillCodeIn, ProjectImportOut, ProjectImportRowResult
from app.repositories import bill_code_repo, organization_repo, project_bill_code_repo, project_repo, role_repo, user_repo
from app.services import org_scope, org_membership_service, organization_service, project_bill_code_service, role_service

MAX_IMPORT_ROWS = 200
MAX_BILL_ROWS = 2000
MAX_IMPORT_BYTES = 2 * 1024 * 1024
PROJECT_HEADERS = ["Project Name", "Client", "Organization", "Manager Email", "Status", "Start Date", "End Date", "Bill Hours Per Day", "Project Code"]
BILL_HEADERS = ["Project Name", "Bill Code", "Role", "Rate", "Description", "Bill Type", "Position"]  # Position = Role
# What the template offers. Project Code is not a column: codes are always generated from the organization's code
# (files that still have the column are accepted; its values are ignored).
TEMPLATE_PROJECT_HEADERS = PROJECT_HEADERS[:-1]
CSV_HEADERS = TEMPLATE_PROJECT_HEADERS + ["Bill Code", "Position", "Rate", "Description", "Bill Type"]
STATUSES = ("active", "completed", "archived")
_BRASS = "7F5923"


# ------------------------------- Template --------------------------------

def _style_header(ws, widths) -> None:
    fill = PatternFill("solid", fgColor=_BRASS)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 22
    for col, width in zip("ABCDEFGHI", widths):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"


def build_template_csv() -> bytes:
    """One row per project; add more rows with the same Project Name to give it more bill codes."""
    import csv
    from io import StringIO
    buf = StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_HEADERS)
    w.writerow(["Website Redesign", "Acme Corp", "", "manager@company.com", "active", "2026-11-01", "2027-03-31", 8,
                "WEB-DEV-01", "Developer", 1500, "Web developer", "billable"])
    w.writerow(["Website Redesign", "", "", "", "", "", "", "", "WEB-QA-01", "Tester", 900, "QA engineer", "billable"])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM so Excel reads it as UTF-8


def build_template(db: Database, user: Optional[dict] = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Projects"
    ws.append(TEMPLATE_PROJECT_HEADERS)
    ws.append(["Website Redesign", "Acme Corp", "", "manager@company.com", "active", "2026-11-01", "2027-03-31", 8])
    _style_header(ws, (30, 24, 24, 30, 14, 14, 14, 20))
    for cell in ws[2]:
        cell.font = Font(italic=True, color="888888")
    dv = DataValidation(type="list", formula1='"active,completed,archived"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"E2:E{MAX_IMPORT_ROWS + 1}")
    for r in range(2, MAX_IMPORT_ROWS + 2):
        ws[f"F{r}"].number_format = "yyyy-mm-dd"
        ws[f"G{r}"].number_format = "yyyy-mm-dd"

    bc = wb.create_sheet("Bill codes")
    bc.append(BILL_HEADERS)
    bc.append(["Website Redesign", "WEB-DEV-01", "Developer", 1500, "Web developer", "billable"])
    _style_header(bc, (30, 22, 26, 14, 30, 16))
    for cell in bc[2]:
        cell.font = Font(italic=True, color="888888")

    lists = wb.create_sheet("Reference")
    lists.append(["Organizations", "Project roles", "Bill codes available to attach"])
    for cell in lists[1]:
        cell.font = Font(bold=True)
    orgs = [o["name"] for o in organization_repo.list_organizations(db) if o["is_active"]]
    roles = [r["name"] for r in role_service.visible_roles(db, user)]
    codes = [b["code"] for b in bill_code_repo.list_bill_codes(db)
             if b["is_active"] and not project_bill_code_repo.get_assignment_for_bill_code(db, b["id"])
             and (not user or user["role"] != "manager" or b.get("created_by") == user["id"])]
    if user and user["role"] == "manager":  # a manager only needs their own organization
        own = org_scope.acting_org(db, user)
        orgs = [o["name"] for o in organization_repo.list_organizations(db) if o["id"] == own]
    for i in range(max(len(orgs), len(roles), len(codes))):
        lists.append([orgs[i] if i < len(orgs) else None, roles[i] if i < len(roles) else None, codes[i] if i < len(codes) else None])
    for col in "ABC":
        lists.column_dimensions[col].width = 32

    info = wb.create_sheet("Instructions")
    lines = [
        ("How to use this template", True),
        ("1. 'Projects' sheet: one project per row. Project Name, Start Date and End Date are required; a row without them is not imported. The grey example rows can be overwritten or deleted.", False),
        ("2. Organization and Manager Email are optional. Organization must match an existing active organization by name; Manager Email must be an existing manager or admin. Blank manager = you.", False),
        ("   Project Code is not needed: every project gets a code made from its organization's code (PRJ-ABC-0001, PRJ-ABC-0002...).", False),
        ("3. Status: active (default), completed or archived. Dates: yyyy-mm-dd (or dd-mm-yyyy), End Date not before Start Date. Bill Hours Per Day: 8 if blank. Project and client names may use letters, numbers, spaces and . & _ - only.", False),
        ("4. 'Bill codes' sheet is OPTIONAL. Add one row per bill code to attach to a project: Project Name (same as on the Projects sheet), Bill Code, optional Role, and Rate.", False),
        ("   A bill code or role that doesn't exist yet is created automatically (a new role gets Employee access; bill codes are active) and attached. Description and Bill Type (billable / non_billable, default billable) are only used when the code is created.", False),
        ("5. Projects are created even without any bill-code rows. A bill-code row that can't be used (already on another project, bad rate...) is skipped and reported; the project is still created.", False),
        ("6. A bill code can belong to only one project, and each role can be mapped to one bill code per project. See the 'Reference' sheet for what exists.", False),
        (f"7. Up to {MAX_IMPORT_ROWS} projects per file. Save as .xlsx and upload it from Projects > Add Project > Import projects.", False),
    ]
    for text, bold in lines:
        info.append([text])
        if bold:
            info.cell(row=info.max_row, column=1).font = Font(bold=True, size=13)
    info.column_dimensions["A"].width = 130
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# -------------------------------- Import ---------------------------------

def _cell(v) -> str:
    return "" if v is None else str(v).strip()


def _safe(key: str, value, *, name_rule: bool = False) -> None:
    """Refuse scripts / HTML / control characters in imported text (the same rules as the API's input guard). With
    `name_rule` (file imports) a name may also only use letters, numbers, spaces and . & _ - ."""
    text = _cell(value)
    if not text:
        return
    problem = input_guard.check_text(key, text)
    if not problem and name_rule:
        problem = input_guard.name_chars_problem(input_guard.label_for(key), text)
    if problem:
        raise ValueError(problem)


def _date(v, label: str) -> Optional[date]:
    if v is None or _cell(v) == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _cell(v)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10] if fmt.startswith("%Y-") else s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"{label} '{s}' isn't a valid date — use yyyy-mm-dd.")


def _sheet_rows(wb, wanted: tuple[str, ...], headers: list[str], required: str):
    """(header index map, [(row number, row)]) for the first sheet whose name matches `wanted`."""
    ws = next((wb[n] for n in wb.sheetnames if n.strip().lower() in wanted), None)
    if ws is None:
        return None
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return None
    header = [_cell(h).lower() for h in rows[0]]
    if required.lower() not in header:
        return None
    idx = {h.lower(): (header.index(h.lower()) if h.lower() in header else None) for h in headers}
    return idx, [(n, r) for n, r in enumerate(rows[1:], start=2) if any(_cell(c) for c in r)]


def _getter(idx):
    def get(row, name):
        i = idx[name.lower()]
        return row[i] if i is not None and i < len(row) else None
    return get


def parse_csv(data: bytes) -> tuple[list[dict], list[str]]:
    """Flat .csv -> (canonical project records, notes). The first row of a project (by name) holds its details;
    every row with a Bill Code adds a bill-code line to it, so more rows with the same name = more bill codes."""
    import csv
    from io import StringIO
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # CSVs saved by older Excel versions
    if not text.strip():
        raise AppError("That file is empty.", code="BAD_FILE")
    delim = max(",;\t", key=text.splitlines()[0].count)  # Excel in some regions saves CSV with ';'
    rows = [tuple(r) for r in csv.reader(StringIO(text), delimiter=delim)]
    header = [_cell(h).lower() for h in rows[0]]
    if "project name" not in header:
        raise AppError("Missing required column: Project Name. Please use the downloadable template.", code="BAD_TEMPLATE")

    def get(row, name):
        for alt in ([name, "role"] if name == "Position" else [name]):
            if alt.lower() in header:
                i = header.index(alt.lower())
                return row[i] if i < len(row) else None
        return None

    records: dict[str, dict] = {}
    for n, row in enumerate(rows[1:], start=2):
        if not any(_cell(c) for c in row):
            continue
        name = _cell(get(row, "Project Name"))
        key = name.lower()
        rec = records.get(key)
        if rec is None:
            if len(records) >= MAX_IMPORT_ROWS:
                raise AppError(f"Too many rows — {MAX_IMPORT_ROWS} projects max per file.", code="TOO_MANY_ROWS")
            rec = records[key] = {
                "row": n, "name": name, "client": get(row, "Client"), "organization": get(row, "Organization"),
                "manager_email": get(row, "Manager Email"), "status": get(row, "Status"), "start_date": get(row, "Start Date"),
                "end_date": get(row, "End Date"), "bill_hours": get(row, "Bill Hours Per Day"), "project_code": None, "bill_codes": [],
            }
        if _cell(get(row, "Bill Code")):
            rec["bill_codes"].append({
                "row": n, "bill_code": get(row, "Bill Code"), "role": get(row, "Position"), "rate": get(row, "Rate"),
                "description": get(row, "Description"), "bill_type": get(row, "Bill Type"),
            })
    if not records:
        raise AppError("No project rows found in that file.", code="BAD_FILE")
    return list(records.values()), []


def parse_workbook(data: bytes) -> tuple[list[dict], list[str]]:
    """Template .xlsx (or .csv) -> (canonical project records, file-level notes)."""
    if len(data) > MAX_IMPORT_BYTES:
        raise AppError("That file is too large (2 MB max).", code="FILE_TOO_LARGE", status_code=413)
    if data[:2] != b"PK":  # not a zip, so not an .xlsx: read it as a .csv
        return parse_csv(data)
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise AppError("Couldn't read that file — upload an .xlsx made from the template.", code="BAD_FILE")

    parsed = _sheet_rows(wb, ("projects",), PROJECT_HEADERS, "Project Name")
    if parsed is None and wb.worksheets:  # fall back to the first sheet
        first = wb.worksheets[0]
        rows = list(first.iter_rows(values_only=True))
        header = [_cell(h).lower() for h in rows[0]] if rows else []
        if "project name" in header:
            idx = {h.lower(): (header.index(h.lower()) if h.lower() in header else None) for h in PROJECT_HEADERS}
            parsed = idx, [(n, r) for n, r in enumerate(rows[1:], start=2) if any(_cell(c) for c in r)]
    if parsed is None:
        raise AppError("Missing required column: Project Name. Please use the downloadable template.", code="BAD_TEMPLATE")
    pidx, project_rows = parsed
    if not project_rows:
        raise AppError("No project rows found in that file.", code="BAD_FILE")
    if len(project_rows) > MAX_IMPORT_ROWS:
        raise AppError(f"Too many rows — {MAX_IMPORT_ROWS} projects max per file.", code="TOO_MANY_ROWS")

    # Optional bill-code sheet, grouped by project name.
    bill_by_project: dict[str, list[dict]] = {}
    parsed_bc = _sheet_rows(wb, ("bill codes", "bill codes & rates", "billcodes"), BILL_HEADERS, "Bill Code")
    if parsed_bc:
        bidx, bill_rows = parsed_bc
        if len(bill_rows) > MAX_BILL_ROWS:
            raise AppError(f"Too many bill-code rows — {MAX_BILL_ROWS} max per file.", code="TOO_MANY_ROWS")
        bget = _getter(bidx)
        for n, row in bill_rows:
            key = _cell(bget(row, "Project Name")).lower()
            bill_by_project.setdefault(key, []).append({
                "row": n, "bill_code": bget(row, "Bill Code"), "role": bget(row, "Role") or bget(row, "Position"), "rate": bget(row, "Rate"),
                "description": bget(row, "Description"), "bill_type": bget(row, "Bill Type"),
            })

    pget = _getter(pidx)
    records, names = [], set()
    for n, row in project_rows:
        name = _cell(pget(row, "Project Name"))
        names.add(name.lower())
        records.append({
            "row": n, "name": name, "client": pget(row, "Client"), "organization": pget(row, "Organization"),
            "manager_email": pget(row, "Manager Email"), "status": pget(row, "Status"), "start_date": pget(row, "Start Date"),
            "end_date": pget(row, "End Date"), "bill_hours": pget(row, "Bill Hours Per Day"), "project_code": pget(row, "Project Code"),
            "bill_codes": bill_by_project.get(name.lower(), []),
        })
    notes = []
    for key, rows in bill_by_project.items():
        if key not in names:
            where = ", ".join(str(r["row"]) for r in rows[:5])
            notes.append(f"Bill codes row(s) {where}: project '{key or '(blank)'}' isn't on the Projects sheet, so they were ignored.")
    return records, notes


def import_projects(db: Database, data: bytes, *, current_user: dict) -> ProjectImportOut:
    records, notes = parse_workbook(data)
    return import_records(db, records, current_user=current_user, notes=notes, strict=True)


def import_records(
    db: Database, records: list[dict], *, current_user: dict, on_duplicate: str = "fail", notes: Optional[list[str]] = None,
    organization_id: Optional[str] = None, strict: bool = False,
) -> ProjectImportOut:
    """The import engine, shared by the Excel template and every connector source.

    `strict` is for files (.xlsx / .csv): Start Date and End Date are required and names may only use letters,
    numbers, spaces and . & _ - . Connector sources keep strict=False; scripts / HTML are refused either way.

    `records` are canonical project dicts (see parse_workbook). `on_duplicate`: 'fail' reports a project
    whose name already exists as a failed row; 'skip' reports it as skipped (right for repeated syncs).
    """
    existing = {p["name"].strip().lower() for p in project_repo.list_projects(db)}
    seen: set[str] = set()
    results: list[ProjectImportRowResult] = []
    # A plain admin tied to an organization imports into that organization only.
    own_org = None if is_superuser(current_user) else current_user.get("organization_id")
    is_mgr = current_user["role"] == "manager"
    if is_mgr:  # a manager imports into their own organization, as the manager of every project
        own_org = org_scope.acting_org(db, current_user)
    if organization_id:  # a connector belongs to one organization: everything it imports lands there
        own_org = organization_id
    used_codes = {(p["project_code"] or "").lower() for p in project_repo.list_projects(db) if p.get("project_code")}

    for rec in records:
        n = rec.get("row", 0)
        name = _cell(rec.get("name"))
        out = ProjectImportRowResult(row=n, name=name or None, status="failed")
        try:
            if not name:
                raise ValueError("Project Name is required.")
            if len(name) > 200:
                raise ValueError("Project Name is too long (200 characters max).")
            _safe("project_name", name, name_rule=strict)
            _safe("client_name", rec.get("client"), name_rule=strict)
            key = name.lower()
            if key in seen:
                raise ValueError("This project name appears more than once in the file.")
            if key in existing:
                if on_duplicate == "skip":
                    out.status = "skipped"
                    out.error = "Already exists, left unchanged."
                    results.append(out)
                    continue
                raise ValueError("A project with this name already exists.")

            code = ""  # project codes are always generated from the organization's code

            status = (_cell(rec.get("status")) or "active").lower()
            if status not in STATUSES:
                raise ValueError("Status must be 'active', 'completed' or 'archived'.")
            start = _date(rec.get("start_date"), "Start Date")
            end = _date(rec.get("end_date"), "End Date")
            if strict and not start:
                raise ValueError("Start Date is required.")
            if strict and not end:
                raise ValueError("End Date is required.")
            if start and end and end < start:
                raise ValueError("End Date can't be before Start Date.")
            raw_hours = rec.get("bill_hours")
            try:
                hours = float(raw_hours) if _cell(raw_hours) else 8.0
            except ValueError:
                raise ValueError("Bill Hours Per Day must be a number.")
            if not 0 < hours <= 24:
                raise ValueError("Bill Hours Per Day must be more than 0 and at most 24.")

            org_name = _cell(rec.get("organization"))
            org_id = None
            if org_name:
                org = organization_repo.get_by_name_ci(db, org_name)
                if not org:
                    raise ValueError(f"Organization '{org_name}' doesn't exist.")
                organization_service.validate_for_project(db, org["id"])
                org_id = org["id"]
            if own_org:
                if org_id and org_id != own_org:
                    raise ValueError(f"Organization '{org_name}' is outside the organization you administer.")
                org_id = own_org

            manager_email = _cell(rec.get("manager_email"))
            manager_id = current_user["id"]
            if manager_email and is_mgr and manager_email.lower() != (current_user.get("email") or "").lower():
                raise ValueError("Managers can import projects for themselves only; leave Manager Email blank.")
            if manager_email and not is_mgr:
                mgr = user_repo.get_by_email_ci(db, manager_email)
                if not mgr:
                    raise ValueError(f"No user with the email '{manager_email}'.")
                if mgr["role"] not in ("manager", "admin"):
                    raise ValueError(f"{manager_email} isn't a manager — a project's manager needs Manager or Admin access.")
                manager_id = mgr["id"]

            if org_id:
                org_membership_service.check_can_manage_project_in(db, user_repo.get_by_id(db, manager_id), org_id)

            project = project_repo.create_project(
                db, organization_id=org_id, name=name, client_name=_cell(rec.get("client")) or None,
                manager_id=manager_id, status=status, start_date=start, end_date=end, bill_hours=hours, member_ids=[],
                project_code=code or None,
            )
            if code:
                used_codes.add(code.lower())
            seen.add(key)
            existing.add(key)
            out.status = "created"
            out.name = name

            # Bill codes are optional and never block the project.
            items: list[ProjectBillCodeIn] = []
            codes_seen: set[str] = set()
            roles_seen: set[str] = set()
            for brow in ([] if is_mgr else (rec.get("bill_codes") or [])):  # bill codes are admin-managed
                label = f"Bill codes row {brow.get('row', '?')}"
                try:
                    code_txt = _cell(brow.get("bill_code"))
                    if not code_txt:
                        raise ValueError("Bill Code is empty.")
                    if len(code_txt) > 50:
                        raise ValueError(f"bill code '{code_txt[:20]}…' is too long (50 characters max).")
                    raw_rate = brow.get("rate")
                    if _cell(raw_rate) == "":
                        raise ValueError(f"Rate is missing for '{code_txt}'.")
                    try:
                        rate = float(raw_rate)
                    except ValueError:
                        raise ValueError(f"Rate '{_cell(raw_rate)}' isn't a number.")
                    if not 0 <= rate <= 9_999_999:
                        raise ValueError(f"Rate for '{code_txt}' must be between 0 and 9,999,999.")
                    role_name = _cell(brow.get("role"))
                    _safe("bill_code", code_txt)
                    _safe("role_name", role_name)
                    _safe("description", brow.get("description"))
                    role_id = None
                    role_missing = False
                    if role_name:
                        role = role_repo.get_role_by_name_ci(db, role_name)
                        if not role:
                            role_missing = True  # created below once the rest of the row is known to be valid
                        else:
                            if role["id"] in roles_seen:
                                raise ValueError(f"role '{role_name}' is already mapped to another bill code on this project.")
                            role_id = role["id"]
                    bill_type = (_cell(brow.get("bill_type")) or "billable").lower().replace(" ", "_").replace("-", "_")
                    if bill_type not in ("billable", "non_billable"):
                        raise ValueError("Bill Type must be 'billable' or 'non_billable'.")
                    # Everything about the row is valid: find the bill code, or create it when it doesn't exist yet.
                    created_role_id = None
                    if role_missing:  # a role that doesn't exist yet is created (Employee access), like a missing bill code
                        try:
                            new_role = role_service.create_role(
                                db, name=role_name, description=None, base_role="employee", organization_id=project.get("organization_id")
                            )
                        except AppError as e:
                            raise ValueError(f"role '{role_name}' doesn't exist and couldn't be created ({e.message})")
                        role_id = created_role_id = new_role.id
                    bc = bill_code_repo.get_by_code_ci(db, code_txt)
                    created_code = False
                    if not bc:
                        bc = bill_code_repo.create_bill_code(
                            db, code=code_txt, description=_cell(brow.get("description")) or None, is_active=True, bill_type=bill_type,
                            organization_id=project.get("organization_id"),
                        )
                        created_code = True
                    if bc["id"] in codes_seen:
                        raise ValueError(f"bill code '{code_txt}' is listed twice for this project.")
                    item = ProjectBillCodeIn(bill_code_id=bc["id"], bill_rate=rate, role_id=role_id)
                    try:
                        project_bill_code_service.validate(db, [item], project["id"], current_user)  # taken elsewhere / inactive
                    except AppError:
                        if created_code:  # don't leave a code behind that we couldn't attach
                            db.execute_write("DELETE FROM bill_codes WHERE id = ?", (bc["id"],))
                        if created_role_id:  # ...or a role
                            db.execute_write("DELETE FROM roles WHERE id = ?", (created_role_id,))
                        raise
                    if created_code:
                        out.bill_codes_created += 1
                    items.append(item)
                    codes_seen.add(bc["id"])
                    if role_id:
                        roles_seen.add(role_id)
                except AppError as e:
                    out.warnings.append(f"{label}: {e.message}")
                except ValueError as e:
                    out.warnings.append(f"{label}: {e}")
            if items:
                try:
                    project_bill_code_service.set_for_project(db, project["id"], items)
                    out.bill_codes_added = len(items)
                except AppError as e:
                    out.warnings.append(f"Bill codes weren't attached: {e.message}")
            db.commit()
        except (ValueError, AppError) as e:
            db.rollback()
            out.status = "failed"
            out.error = e.message if isinstance(e, AppError) else str(e)
        results.append(out)

    created = sum(1 for r in results if r.status == "created")
    skipped = sum(1 for r in results if r.status == "skipped")
    return ProjectImportOut(
        created=created, skipped=skipped, failed=len(results) - created - skipped,
        bill_codes_added=sum(r.bill_codes_added for r in results),
        bill_codes_created=sum(r.bill_codes_created for r in results),
        warnings=notes or [], results=results,
    )

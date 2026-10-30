"""
Imports tasks and milestones into existing projects from canonical records (a connector run).

A record is {row, project, external_id, name, description, type, status, owner, start_date, due_date, estimated_hours, depends_on}.
  * The project is matched by name and must already exist. A plain admin tied to an organization can only
    import into that organization's projects.
  * An existing task is found by its reference (external id) in that project, else by its name.
    on_existing: 'skip' leaves it alone, 'update' refreshes it from the source, 'fail' reports an error.
  * An owner is found by email (or full name). One who can't be found, or isn't on the project, never blocks the
    task: it is imported without an owner and the row carries a warning.
  * "depends_on" lists predecessors (references or names, comma or semicolon separated). They are linked after all rows
    are in, so a task may depend on one further down the file; unknown or looping ones become warnings.
Each task is committed on its own, so one bad row never loses the others.
"""
import re
from datetime import date, datetime
from io import BytesIO
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

from app.db.database import Database
from app.dependencies import is_admin, is_superuser
from app.gateway.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.models.project import ProjectImportOut, ProjectImportRowResult
from app.repositories import project_repo, task_repo, user_repo
from app.services import task_service
from app.services import connector_sources as src
from app.services.project_import_service import _cell, _date, _style_header

STATUS_WORDS = {
    "todo": ("todo", "to do", "to-do", "open", "new", "backlog", "not started", "planned", "pending", "created"),
    "in_progress": ("in progress", "in_progress", "inprogress", "wip", "started", "doing", "active", "ongoing", "in development"),
    "blocked": ("blocked", "on hold", "hold", "impediment", "waiting"),
    "done": ("done", "complete", "completed", "closed", "resolved", "finished", "delivered"),
    "cancelled": ("cancelled", "canceled", "dropped", "rejected", "wont do", "won't do", "wontfix", "abandoned"),
}
_WORD_TO_STATUS = {w: st for st, words in STATUS_WORDS.items() for w in words}
_MILESTONE_WORDS = {"milestone", "ms", "true", "yes", "y", "1"}


def normalize_status(value) -> Optional[str]:
    """None when blank; raises ValueError for a word we can't place."""
    text = _cell(value).lower().replace("_", " ").strip()
    if not text:
        return None
    key = text if text in _WORD_TO_STATUS else text.replace(" ", "_")
    if key in STATUS_WORDS:
        return key
    if text in _WORD_TO_STATUS:
        return _WORD_TO_STATUS[text]
    raise ValueError(f"Status '{_cell(value)}' isn't recognised. Use todo, in progress, blocked, done or cancelled "
                     "(or add it under 'Status value mapping').")


def is_milestone(value) -> Optional[bool]:
    text = _cell(value).lower()
    if not text:
        return None
    return text in _MILESTONE_WORDS or "milestone" in text


def _number(value, label: str) -> Optional[float]:
    if _cell(value) == "":
        return None
    try:
        n = float(str(value).replace(",", "").strip())
    except ValueError:
        raise ValueError(f"{label} '{_cell(value)}' isn't a number.")
    if n < 0 or n > 100_000:
        raise ValueError(f"{label} must be between 0 and 100,000.")
    return n


def _find_project(db: Database, name: str, own_org: Optional[str], cache: dict, manager_id: Optional[str] = None) -> dict:
    key = name.lower()
    if key not in cache:
        cache[key] = (db.fetch_all("SELECT id FROM projects WHERE LOWER(name) = LOWER(?)", (name,))
                      or db.fetch_all("SELECT id FROM projects WHERE LOWER(project_code) = LOWER(?)", (name,)))  # a project code works too
    rows = cache[key]
    if not rows:
        raise ValueError(f"Project '{name}' doesn't exist (matched by name or project code). Create it first (or import it with a project connector).")
    if len(rows) > 1:
        raise ValueError(f"More than one project is named '{name}'.")
    project = task_service._project(db, rows[0]["id"])
    if own_org and project.get("organization_id") != own_org:
        raise ValueError(f"Project '{name}' is outside the organization you administer.")
    if manager_id and project.get("manager_id") != manager_id:
        raise ValueError(f"You can only import tasks into projects you manage; '{name}' is managed by someone else.")
    return project


def _find_owner(db: Database, project: dict, who: str) -> tuple[Optional[str], Optional[str]]:
    """(owner id, warning)."""
    user = user_repo.get_by_email_ci(db, who) if "@" in who else None
    if not user:
        matches = db.fetch_all("SELECT id FROM users WHERE LOWER(full_name) = LOWER(?)", (who,))
        if len(matches) > 1:
            return None, f"More than one user is named '{who}', so the task has no owner."
        user = user_repo.get_by_id(db, matches[0]["id"]) if matches else None
    if not user:
        return None, f"No user '{who}', so the task has no owner."
    if not task_repo.user_on_project(db, project["id"], user["id"]):
        return None, f"{who} isn't on this project (assign them first), so the task has no owner."
    return user["id"], None


def _link_predecessors(db: Database, project: dict, task_id: str, text: str, out) -> None:
    """Sets the task's predecessors from a list of references / names; anything unusable becomes a warning."""
    keep: list[str] = []
    for ref in [x.strip() for x in re.split(r"[,;|\n]", text) if x.strip()]:
        dep = task_repo.get_by_external(db, project["id"], ref) or task_repo.get_by_name(db, project["id"], ref)
        if not dep:
            out.warnings = [*(out.warnings or []), f"Depends on \"{ref}\", which isn't a task of this project."]
        elif dep["id"] == task_id:
            out.warnings = [*(out.warnings or []), "A task can't depend on itself."]
        else:
            keep.append(dep["id"])
    final: list[str] = []
    for dep_id in keep:
        try:
            task_service.check_deps(db, project["id"], task_id, [*final, dep_id])
            final.append(dep_id)
        except AppError as e:
            out.warnings = [*(out.warnings or []), e.message]
    if final:
        task_repo.set_deps(db, task_id, final)


def import_records(
    db: Database, records: list[dict], *, current_user: dict, on_existing: str = "skip", notes: Optional[list[str]] = None,
    organization_id: Optional[str] = None
) -> ProjectImportOut:
    own_org = None if is_superuser(current_user) else current_user.get("organization_id")
    if organization_id:  # a connector belongs to one organization: it only reaches that organization's projects
        own_org = organization_id
    manager_only = None if is_admin(current_user) else current_user["id"]  # a manager imports into their own projects only
    projects: dict = {}
    results: list[ProjectImportRowResult] = []
    counts = {"created": 0, "updated": 0, "skipped": 0, "failed": 0}
    links: list[tuple] = []  # (row result, project, task id, "depends on" text), resolved once every row is in

    for rec in records:
        n = rec.get("row", 0)
        pname, name = _cell(rec.get("project")), _cell(rec.get("name"))
        out = ProjectImportRowResult(row=n, name=(f"{pname} › {name}" if pname else name) or None, status="failed")
        try:
            if not pname:
                raise ValueError("Project is required (map a project field, or set a default project).")
            if not name:
                raise ValueError("Task name is required.")
            if len(name) > 255:
                raise ValueError("Task name is too long (255 characters max).")
            project = _find_project(db, pname, own_org, projects, manager_only)

            values: dict = {}
            milestone = is_milestone(rec.get("type"))
            if milestone is not None:
                values["is_milestone"] = milestone
            status = normalize_status(rec.get("status"))
            if status:
                values["status"] = status
            start, due = _date(rec.get("start_date"), "Start date"), _date(rec.get("due_date"), "Due date")
            if start:
                values["start_date"] = start
            if due:
                values["due_date"] = due
            hours = _number(rec.get("estimated_hours"), "Estimated hours")
            if hours is not None:
                values["estimated_hours"] = hours
            if _cell(rec.get("description")):
                values["description"] = _cell(rec["description"])[:4000]
            ext = _cell(rec.get("external_id"))[:100] or None
            if ext:
                values["external_id"] = ext

            existing = (task_repo.get_by_external(db, project["id"], ext) if ext else None) or task_repo.get_by_name(db, project["id"], name)
            if existing and on_existing == "skip":
                out.status, out.error = "skipped", "Already exists, left unchanged."
                counts["skipped"] += 1
                results.append(out)
                continue
            if existing and on_existing == "fail":
                raise ValueError("A task with this name or reference already exists in the project.")

            warnings: list[str] = []
            if _cell(rec.get("owner")):
                owner_id, warn = _find_owner(db, project, _cell(rec["owner"]))
                if warn:
                    warnings.append(warn)
                elif owner_id:
                    values["owner_id"] = owner_id

            final = {**(existing or {"is_milestone": 0, "status": "todo"}), **values, "name": name}
            if final.get("is_milestone") and final.get("estimated_hours") not in (None, 0, 0.0):
                values["estimated_hours"] = final["estimated_hours"] = None
                warnings.append("A milestone has no hours estimate, so it was ignored.")
            task_service._validate(db, project, final)
            if "status" in values:
                values["completed_at"] = task_service._completion(values["status"], existing)

            if existing:
                if name.lower() != existing["name"].lower():
                    clash = task_repo.get_by_name(db, project["id"], name)
                    if clash and clash["id"] != existing["id"]:
                        raise ValueError(f"Another task in this project is already named '{name}'.")
                    values["name"] = name
                task_repo.update(db, existing["id"], values)
                task_id = existing["id"]
                out.status = "updated"
                counts["updated"] += 1
            else:
                task_id = task_repo.create(db, project_id=project["id"], created_by=current_user["id"], values={**values, "name": name})["id"]
                out.status = "created"
                counts["created"] += 1
            out.warnings = warnings
            if _cell(rec.get("depends_on")):
                links.append((out, project, task_id, _cell(rec["depends_on"])))
            db.commit()
        except (ValueError, AppError) as e:
            db.rollback()
            out.status, out.error = "failed", getattr(e, "message", None) or str(e)
            counts["failed"] += 1
        results.append(out)

    # Predecessors are resolved last: a task can depend on one further down the file.
    for out, project, task_id, text in links:
        try:
            _link_predecessors(db, project, task_id, text, out)
            db.commit()
        except Exception:  # a bad link never fails the task itself
            db.rollback()
            out.warnings = [*(out.warnings or []), "Its dependencies could not be saved."]

    return ProjectImportOut(
        target="tasks", created=counts["created"], updated=counts["updated"], skipped=counts["skipped"], failed=counts["failed"],
        bill_codes_added=0, bill_codes_created=0, warnings=notes or [], results=results,
    )


# ------------------------------------------------------------ Excel import ---
# The same engine as a connector run, fed from a fixed-layout workbook (see build_template).

MAX_IMPORT_ROWS = src.MAX_TASKS   # rows per file
TEMPLATE_ROWS = 500                # rows the template pre-formats (drop-downs, date format)
TEMPLATE_HEADERS = ["Project", "Task", "Reference", "Type", "Status", "Owner", "Start Date", "Due Date", "Estimated Hours", "Description", "Depends On"]
STATUS_LABELS = ["todo", "in_progress", "blocked", "done", "cancelled"]


def _importable_projects(db: Database, user: dict) -> list[dict]:
    rows = project_repo.list_projects(db, status="active", search=None, member_id=None, include_history=False)
    return sorted((p for p in rows if is_admin(user) or p.get("manager_id") == user["id"]), key=lambda p: p["name"].lower())


def _target_project(db: Database, user: dict, project_id: Optional[str]) -> Optional[dict]:
    if not project_id:
        return None
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    if not task_service.can_manage(user, project):
        raise ForbiddenError("Only the project's manager can import tasks into it.")
    return project


def build_template(db: Database, user: dict, project_id: Optional[str] = None) -> bytes:
    project = _target_project(db, user, project_id)
    pname = project["name"] if project else "Your project name"
    wb = Workbook()
    ws = wb.active
    ws.title = "Tasks"
    ws.append(TEMPLATE_HEADERS)
    ws.append([pname, "Define the data model", "PRJ-1", "Task", "in_progress", "", "2026-11-02", "2026-11-13", 24, "Entities, fields and relations", ""])
    ws.append([pname, "Build the importer", "PRJ-2", "Task", "todo", "", "2026-11-16", "2026-11-27", 40, "", "PRJ-1"])
    ws.append([pname, "Beta ready", "PRJ-3", "Milestone", "todo", "", "", "2026-12-04", "", "", "PRJ-1; PRJ-2"])
    _style_header(ws, (30, 34, 14, 12, 14, 28, 14, 14, 16, 40, 20))
    ws.column_dimensions["K"].width = 20
    for row in ws.iter_rows(min_row=2, max_row=4):
        for cell in row:
            cell.font = Font(italic=True, color="888888")
    types = DataValidation(type="list", formula1='"Task,Milestone"', allow_blank=True)
    statuses = DataValidation(type="list", formula1='"' + ",".join(STATUS_LABELS) + '"', allow_blank=True)
    ws.add_data_validation(types)
    ws.add_data_validation(statuses)
    types.add(f"D2:D{TEMPLATE_ROWS + 1}")
    statuses.add(f"E2:E{TEMPLATE_ROWS + 1}")
    for r in range(2, TEMPLATE_ROWS + 2):
        ws[f"G{r}"].number_format = "yyyy-mm-dd"
        ws[f"H{r}"].number_format = "yyyy-mm-dd"

    ref = wb.create_sheet("Reference")
    ref.append(["Projects you can import into", "People on the selected project (Owner)", "Owner email"])
    for cell in ref[1]:
        cell.font = Font(bold=True)
    names = [p["name"] for p in _importable_projects(db, user)]
    people: list[tuple[str, str]] = []
    if project:
        for u in db.fetch_all(
            """
            SELECT DISTINCT u.full_name, u.email FROM users u WHERE u.id IN (
                SELECT manager_id FROM projects WHERE id = ?
                UNION SELECT user_id FROM project_members WHERE project_id = ?
                UNION SELECT user_id FROM project_assignments WHERE project_id = ?
            ) ORDER BY u.full_name
            """, (project["id"], project["id"], project["id"]),
        ):
            people.append((u["full_name"], u["email"]))
    for i in range(max(len(names), len(people))):
        ref.append([names[i] if i < len(names) else None, people[i][0] if i < len(people) else None, people[i][1] if i < len(people) else None])
    for col, w in zip("ABC", (40, 34, 36)):
        ref.column_dimensions[col].width = w

    info = wb.create_sheet("Instructions")
    lines = [
        ("How to use this template", True),
        ("1. 'Tasks' sheet: one task or milestone per row. Required: Task. Project is required too, unless you pick the project when you upload (then blank rows use it).", False),
        ("2. The grey example rows can be overwritten or deleted. Project must match an existing project by name (see the 'Reference' sheet).", False),
        ("3. Type: Task (default) or Milestone. A milestone needs a Due Date and has no Estimated Hours.", False),
        ("4. Status: todo (default), in_progress, blocked, done or cancelled. Common words such as Open, In Progress, Closed or Done are understood too.", False),
        ("5. Owner: an email address or full name of someone on the project (its manager, a member or an assigned person). Otherwise the task is imported without an owner and the row carries a warning.", False),
        ("6. Dates: yyyy-mm-dd (or a real Excel date). Estimated Hours: a number; hours logged on the task are compared with it.", False),
        ("7. Reference is an optional ID (for example a Jira key). It is how the next import finds the same task again; without one the task name is used.", False),
        ("8. Depends On: the References (or names) of tasks that must finish first, separated by commas or semicolons. They may be further down the file; unknown ones are skipped with a warning.", False),
        ("9. When you upload you choose what happens to tasks that already exist: skip them, or update them from the file.", False),
        (f"10. Up to {MAX_IMPORT_ROWS:,} rows per file. Save as .xlsx and upload it from Tasks > the arrow next to Task > Import from Excel.", False),
    ]
    for text, bold in lines:
        info.append([text])
        if bold:
            info.cell(row=info.max_row, column=1).font = Font(bold=True, size=13)
    info.column_dimensions["A"].width = 140
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def import_xlsx(
    db: Database, data: bytes, filename: str, *, current_user: dict, project_id: Optional[str], on_existing: str
) -> ProjectImportOut:
    """Imports the rows of an Excel workbook (the template's layout, matched by column name)."""
    if on_existing not in ("skip", "update"):
        raise ConflictError("On re-import must be skip or update.")
    if not (filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise AppError("Choose an Excel file (.xlsx).", code="BAD_FILE")
    if not data:
        raise AppError("That file is empty.", code="BAD_FILE")
    if len(data) > 10 * 1024 * 1024:
        raise AppError("That file is too large (10 MB max).", code="FILE_TOO_LARGE", status_code=413)
    project = _target_project(db, current_user, project_id)
    source = src.parse_bytes(data, "xlsx", {}, filename)
    if not source.tables:
        raise AppError("No data found in that file.", code="BAD_FILE")
    sheet = next((n for n in source.tables if n.strip().lower() in ("tasks", "task", "issues", "work items")), None) or next(iter(source.tables))
    headers = list(source.tables[sheet][0].keys()) if source.tables[sheet] else []
    if not headers:
        raise AppError(f"The '{sheet}' sheet has no rows.", code="BAD_FILE")
    keys = [k for k, *_ in src.TASK_FIELDS]
    fields = src._suggest(headers, keys, synonyms=src._TASK_SYNONYMS)
    if not fields.get("name"):
        raise AppError("Couldn't find a 'Task' column. Use the template's headers.", code="BAD_FILE")
    mapping: dict = {"fields": fields, "sheet": sheet}
    if project:
        mapping["defaults"] = {"project": project["name"]}
    elif not fields.get("project"):
        raise AppError("The file has no 'Project' column. Add one, or choose the project to import into.", code="BAD_FILE")
    records, notes = src.build_task_records(source, mapping)
    if project:
        notes = [*notes, f"Rows without a project were imported into \"{project['name']}\"."]
    return import_records(db, records, current_user=current_user, on_existing=on_existing, notes=notes)

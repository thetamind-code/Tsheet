"""
Business logic for custom roles: create one, bulk-import from an .xlsx
template, delete, and assign one to a user. See app/models/role.py for how
a custom role relates to the real access role (users.role).

"Superuser can't be created with this feature" is enforced here: the superuser
flag is never set or cleared by anything in this module, the superuser account
can't be reassigned, and a role NAME that normalizes to a reserved word
(superuser / admin / ...) or to a built-in role is rejected outright. A role
may carry "admin" access, but only a superuser can create or assign one.
"""
import re
from io import BytesIO
from typing import Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from app.db.database import Database
from app.gateway.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.models.role import RoleImportOut, RoleImportRowResult, RoleOut
from app.repositories import assignment_repo, organization_repo, role_repo, user_repo
from app.services import org_scope

MAX_IMPORT_ROWS = 200
MAX_IMPORT_BYTES = 1 * 1024 * 1024
TEMPLATE_HEADERS = ["Role Name", "Description", "Access Level"]

_RESERVED = {"superuser", "admin", "administrator", "root", "owner", "sysadmin"}
_BUILT_IN = {"employee", "manager"}
ACCESS_LEVELS = ("employee", "manager", "admin")


def _norm(name: str) -> str:
    return re.sub(r"[\s_\-\.]+", "", name).lower()


def _validate_name(db: Database, name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise ValueError("Role name is required.")
    if len(name) > 100:
        raise ValueError("Role name must be 100 characters or fewer.")
    n = _norm(name)
    if n in _RESERVED:
        raise ValueError("Superuser/admin roles can't be created here.")
    if n in _BUILT_IN:
        raise ValueError(f"'{name}' is already a built-in role.")
    if role_repo.get_role_by_name_ci(db, name):
        raise ValueError("A role with this name already exists.")
    return name


def _to_out(row: dict) -> RoleOut:
    return RoleOut(**{**row, "user_count": int(row.get("user_count") or 0)})


def visible_roles(db: Database, user: Optional[dict]) -> list[dict]:
    """Superuser: all. Org admin: their organization's. Manager: only positions they created, plus ones used on
    projects they manage (never another manager's)."""
    rows = role_repo.list_roles(db)
    if not user:
        return rows
    if user["role"] == "manager":
        mine = role_repo.managed_role_ids(db, user["id"])
        return [r for r in rows if r.get("created_by") == user["id"] or r["id"] in mine]
    allowed = org_scope.allowed_orgs(db, user)
    return [r for r in rows if org_scope.row_allowed(r, allowed)]


def can_see_role(db: Database, user: dict, role_id: str) -> bool:
    return any(r["id"] == role_id for r in visible_roles(db, user))


def list_roles(db: Database, user: Optional[dict] = None) -> list[RoleOut]:
    return [_to_out(r) for r in visible_roles(db, user)]


def set_organization(db: Database, role_id: str, organization_id: Optional[str]) -> RoleOut:
    if not role_repo.get_role(db, role_id):
        raise NotFoundError("Role not found.")
    if organization_id and not organization_repo.get_organization(db, organization_id):
        raise NotFoundError("Organization not found.")
    return _to_out(role_repo.set_organization(db, role_id, organization_id or None))


def create_role(
    db: Database, *, name: str, description: Optional[str], base_role: str, allow_admin: bool = False,
    organization_id: Optional[str] = None, actor: Optional[dict] = None, position_code: Optional[str] = None,
) -> RoleOut:
    if actor:
        organization_id = org_scope.acting_org(db, actor) if actor["role"] == "manager" else org_scope.stamp_org(actor, organization_id)
    if organization_id and not organization_repo.get_organization(db, organization_id):
        raise NotFoundError("Organization not found.")
    if base_role not in ACCESS_LEVELS:
        raise ForbiddenError("Roles can only carry Employee, Manager or Admin access.")
    if base_role == "admin" and not allow_admin:
        raise ForbiddenError("Only the superuser can create a role with Admin access.")
    try:
        name = _validate_name(db, name)
    except ValueError as e:
        raise ConflictError(str(e)) if "exists" in str(e) or "built-in" in str(e) else AppError(str(e), code="VALIDATION_ERROR")
    code = (position_code or "").strip()
    if code and role_repo.get_by_position_code(db, code):
        raise ConflictError(f"Position code '{code}' is already used.")
    row = role_repo.create_role(
        db, name=name, description=(description or "").strip() or None, base_role=base_role, organization_id=organization_id,
        created_by=actor["id"] if actor else None, position_code=code or None,
    )
    return _to_out(row)


def delete_role(db: Database, role_id: str, actor: Optional[dict] = None) -> None:
    role = role_repo.get_role(db, role_id)
    if not role or (actor and not (
        role.get("created_by") == actor["id"] if actor["role"] == "manager"
        else org_scope.row_allowed(role, org_scope.allowed_orgs(db, actor))
    )):
        raise NotFoundError("Role not found.")
    if assignment_repo.count_for_role(db, role_id):
        raise ConflictError("This role is used by project assignments, so it can't be deleted.")
    role_repo.delete_role(db, role_id)


def assign_role(db: Database, user_id: str, role_id: Optional[str], *, actor_is_superuser: bool = False, actor: Optional[dict] = None) -> dict:
    if actor:
        org_scope.ensure_user(db, actor, user_id)
    user = user_repo.get_by_id(db, user_id)
    if not user:
        raise NotFoundError("User not found.")
    if user["role"] == "admin" and user.get("is_superuser"):
        raise ForbiddenError("The superuser account can't be changed.")
    if role_id is None:
        if user["role"] == "admin" and not actor_is_superuser:
            raise ForbiddenError("Only the superuser can change an Admin account.")
        return user_repo.update_user(db, user_id, {"role_id": None})
    role = role_repo.get_role(db, role_id)
    if not role or (actor and not org_scope.row_allowed(role, org_scope.allowed_orgs(db, actor))):
        raise NotFoundError("Role not found.")
    if (role["base_role"] == "admin" or user["role"] == "admin") and not actor_is_superuser:
        raise ForbiddenError("Only the superuser can grant or remove Admin access.")
    fields = {"role_id": role["id"], "role": role["base_role"]}
    # Leaving the Admin role also ends their organization tie.
    if user["role"] == "admin" and role["base_role"] != "admin" and user.get("organization_id"):
        fields["organization_id"] = None
    return user_repo.update_user(db, user_id, fields)


# ------------------------------- Template --------------------------------

def build_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Roles"
    ws.append(TEMPLATE_HEADERS)
    ws.append(["Team Lead", "Leads a small team day to day", "manager"])  # example row — overwrite or delete
    fill = PatternFill("solid", fgColor="1F3558")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(vertical="center")
    for col, width in zip("ABC", (28, 48, 16)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    for cell in ws[2]:
        cell.font = Font(italic=True, color="888888")
    dv = DataValidation(type="list", formula1='"employee,manager,admin"', allow_blank=True)
    dv.error = "Access Level must be employee, manager or admin."
    ws.add_data_validation(dv)
    dv.add(f"C2:C{MAX_IMPORT_ROWS + 1}")

    info = wb.create_sheet("Instructions")
    lines = [
        ("How to use this template", True),
        ("1. Fill one role per row on the 'Roles' sheet. The grey example row can be overwritten or deleted.", False),
        ("2. Role Name is required and must be unique.", False),
        ("3. Description is optional.", False),
        ("4. Access Level: 'employee', 'manager' or 'admin' — the access people with this role get. Blank = employee. 'admin' rows are only accepted from the superuser.", False),
        ("5. A Superuser role can NOT be created here — that is not an access level, and a role named Superuser/Admin is rejected.", False),
        (f"6. Up to {MAX_IMPORT_ROWS} roles per file. Save as .xlsx and upload it on the Assign Role page.", False),
    ]
    for text, bold in lines:
        info.append([text])
        if bold:
            info.cell(row=info.max_row, column=1).font = Font(bold=True, size=13)
    info.column_dimensions["A"].width = 100
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# -------------------------------- Import ---------------------------------

def _cell(v) -> str:
    return "" if v is None else str(v).strip()


def import_roles(db: Database, data: bytes, *, allow_admin: bool = False, actor: Optional[dict] = None) -> RoleImportOut:
    org_id = (org_scope.acting_org(db, actor) if actor and actor['role'] == 'manager' else org_scope.stamp_org(actor)) if actor else None
    if len(data) > MAX_IMPORT_BYTES:
        raise AppError("That file is too large (1 MB max).", code="FILE_TOO_LARGE", status_code=413)
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise AppError("Couldn't read that file — upload an .xlsx made from the template.", code="BAD_FILE")
    ws = wb["Roles"] if "Roles" in wb.sheetnames else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise AppError("That file is empty.", code="BAD_FILE")

    header = [_cell(h).lower() for h in rows[0]]
    if "role name" not in header:
        raise AppError("Missing required column: Role Name. Please use the downloadable template.", code="BAD_TEMPLATE")
    idx = {h.lower(): (header.index(h.lower()) if h.lower() in header else None) for h in TEMPLATE_HEADERS}

    def get(row, name) -> str:
        i = idx[name]
        return _cell(row[i]) if i is not None and i < len(row) else ""

    data_rows = [(n, r) for n, r in enumerate(rows[1:], start=2) if any(_cell(c) for c in r)]
    if not data_rows:
        raise AppError("No role rows found in that file.", code="BAD_FILE")
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise AppError(f"Too many rows — {MAX_IMPORT_ROWS} roles max per file.", code="TOO_MANY_ROWS")

    results: list[RoleImportRowResult] = []
    seen: set[str] = set()
    for n, row in data_rows:
        name = get(row, "role name")
        access = (get(row, "access level") or "employee").lower()
        out = RoleImportRowResult(row=n, name=name or None, base_role=access, status="failed")
        try:
            if access not in ACCESS_LEVELS:
                raise ValueError("Access Level must be 'employee', 'manager' or 'admin'.")
            if access == "admin" and not allow_admin:
                raise ValueError("Only the superuser can create a role with Admin access.")
            clean = _validate_name(db, name)
            if _norm(clean) in seen:
                raise ValueError("This role name appears more than once in the file.")
            role_repo.create_role(db, name=clean, description=get(row, "description") or None, base_role=access, organization_id=org_id,
                             created_by=actor["id"] if actor else None)
            seen.add(_norm(clean))
            out.status = "created"
            out.name = clean
        except ValueError as e:
            out.error = str(e)
        results.append(out)

    created = sum(1 for r in results if r.status == "created")
    return RoleImportOut(created=created, failed=len(results) - created, results=results)

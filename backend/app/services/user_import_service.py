"""
Superuser-side account creation: one user at a time, or in bulk from an
.xlsx file filled in from the downloadable template.

Passwords: a row/form may supply one (checked against the normal password
policy); left blank, a strong temporary password is generated and returned
exactly once in the result — there's no email-invite flow in Tsheet, so the
superuser hands it over themselves. Nothing here assigns a license seat;
that's still done from the Activation Codes page, and a user can't sign in
until they have one.
"""
import re
import secrets
import string
from io import BytesIO
from typing import Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import EmailStr, TypeAdapter, ValidationError

from app.core.password_policy import validate_password_strength
from app.core.security import hash_password
from app.db.database import Database
from app.gateway.errors import AppError, ConflictError, NotFoundError
from app.models.user import UserCreatedOut, UserImportOut, UserImportRowResult, UserOut
from app.repositories import user_repo
from app.services import org_scope

MAX_IMPORT_ROWS = 500
MAX_IMPORT_BYTES = 2 * 1024 * 1024

TEMPLATE_HEADERS = ["Full Name", "Email", "Role", "Manager Email", "Password"]
_EMAIL = TypeAdapter(EmailStr)


def generate_temp_password(length: int = 14) -> str:
    """Random password that always satisfies the password policy."""
    specials = "!@#$%^&*-_=+?"
    alphabet = string.ascii_letters + string.digits + specials
    while True:
        pw = (
            secrets.choice(string.ascii_uppercase)
            + secrets.choice(string.ascii_lowercase)
            + secrets.choice(string.digits)
            + secrets.choice(specials)
            + "".join(secrets.choice(alphabet) for _ in range(length - 4))
        )
        chars = list(pw)
        secrets.SystemRandom().shuffle(chars)
        pw = "".join(chars)
        try:
            return validate_password_strength(pw)
        except ValueError:
            continue


def _resolve_manager(
    db: Database,
    manager_id: Optional[str] = None,
    manager_email: Optional[str] = None,
    actor: Optional[dict] = None,
) -> str:
    """Who the new person reports to is required: it is also how they get their organization. The boss can be a
    Manager or an Admin (never the superuser). An org Admin can only pick people of their own organization."""
    if manager_id:
        mgr = user_repo.get_by_id(db, manager_id)
    elif manager_email:
        mgr = user_repo.get_by_email_ci(db, manager_email)
    else:
        raise AppError("Choose who this person reports to (a Manager or an Admin).",
                       code="VALIDATION_ERROR", status_code=422)
    if not mgr or mgr["role"] not in ("manager", "admin") or mgr.get("is_superuser"):
        raise NotFoundError("Reports-to person not found. They must be an existing user with the Manager or Admin role.")
    if actor is not None:
        try:
            org_scope.ensure_user(db, actor, mgr["id"])
        except NotFoundError:
            raise NotFoundError("Reports-to person not found in your organization.")
    return mgr["id"]


def create_user(
    db: Database,
    *,
    email: str,
    full_name: str,
    role: str,
    manager_id: Optional[str] = None,
    manager_email: Optional[str] = None,
    password: Optional[str] = None,
    actor: Optional[dict] = None,
) -> UserCreatedOut:
    email = email.strip()
    if user_repo.get_by_email_ci(db, email):
        raise ConflictError("An account with this email already exists.")
    resolved_manager = _resolve_manager(db, manager_id, manager_email, actor)
    temp_password = None
    if not password:
        password = temp_password = generate_temp_password()
    user = user_repo.create_user(
        db,
        email=email,
        full_name=full_name.strip(),
        role=role,
        hashed_password=hash_password(password),
        auth_provider="local",
        manager_id=resolved_manager,
    )
    return UserCreatedOut(user=UserOut(**user), temporary_password=temp_password)


# ------------------------------- Template --------------------------------

def build_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Users"
    ws.append(TEMPLATE_HEADERS)
    ws.append(["Jane Doe", "jane.doe@example.com", "employee", "manager@example.com", ""])  # example row — delete or overwrite

    head_fill = PatternFill("solid", fgColor="1F3558")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(vertical="center")
    for col, width in zip("ABCDE", (26, 34, 14, 34, 24)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    for cell in ws[2]:
        cell.font = Font(italic=True, color="888888")

    dv = DataValidation(type="list", formula1='"employee,manager"', allow_blank=True)
    dv.error = "Role must be employee or manager."
    ws.add_data_validation(dv)
    dv.add(f"C2:C{MAX_IMPORT_ROWS + 1}")

    info = wb.create_sheet("Instructions")
    lines = [
        ("How to use this template", True),
        ("1. Fill one user per row on the 'Users' sheet. The grey example row can be overwritten or deleted.", False),
        ("2. Full Name and Email are required.", False),
        ("3. Role: 'employee' or 'manager'. Leave blank for employee.", False),
        ("4. Manager Email (required): the email of an EXISTING Manager or Admin this person reports to.", False),
        ("5. Password (optional): leave blank and a strong temporary password is generated for you.", False),
        ("   If you do set one: at least 10 characters with upper & lower case, a number and a symbol.", False),
        (f"6. Up to {MAX_IMPORT_ROWS} users per file. Save as .xlsx and upload it on the Assign Role page.", False),
        ("7. Importing creates accounts only — assign license seats afterwards on the Activation Codes page.", False),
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


def import_users(db: Database, data: bytes, actor: Optional[dict] = None) -> UserImportOut:
    if len(data) > MAX_IMPORT_BYTES:
        raise AppError("That file is too large (2 MB max).", code="FILE_TOO_LARGE", status_code=413)
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise AppError("Couldn't read that file — upload an .xlsx made from the template.", code="BAD_FILE")

    ws = wb["Users"] if "Users" in wb.sheetnames else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise AppError("That file is empty.", code="BAD_FILE")

    header = [_cell(h).lower() for h in rows[0]]
    wanted = [h.lower() for h in TEMPLATE_HEADERS]
    missing = [h for h in TEMPLATE_HEADERS[:2] if h.lower() not in header]
    if missing:
        raise AppError(
            f"Missing required column(s): {', '.join(missing)}. Please use the downloadable template.",
            code="BAD_TEMPLATE",
        )
    idx = {name: header.index(name) if name in header else None for name in wanted}

    def get(row, name) -> str:
        i = idx[name]
        return _cell(row[i]) if i is not None and i < len(row) else ""

    data_rows = [(n, r) for n, r in enumerate(rows[1:], start=2) if any(_cell(c) for c in r)]
    if not data_rows:
        raise AppError("No user rows found in that file.", code="BAD_FILE")
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise AppError(f"Too many rows — {MAX_IMPORT_ROWS} users max per file.", code="TOO_MANY_ROWS")

    results: list[UserImportRowResult] = []
    seen: set[str] = set()
    for n, row in data_rows:
        full_name, email = get(row, "full name"), get(row, "email")
        role = (get(row, "role") or "employee").lower()
        mgr_email, password = get(row, "manager email"), get(row, "password")
        out = UserImportRowResult(row=n, full_name=full_name or None, email=email or None, role=role, status="failed")
        try:
            if not full_name:
                raise ValueError("Full Name is required.")
            if not email:
                raise ValueError("Email is required.")
            try:
                email = str(_EMAIL.validate_python(email))
            except ValidationError:
                raise ValueError("That isn't a valid email address.")
            if role not in ("employee", "manager"):
                raise ValueError("Role must be 'employee' or 'manager'.")
            if not mgr_email:
                raise ValueError("Manager Email is required: the Manager or Admin this person reports to.")
            if email.lower() in seen:
                raise ValueError("This email appears more than once in the file.")
            if password:
                validate_password_strength(password)
            created = create_user(
                db,
                email=email,
                full_name=full_name,
                role=role,
                manager_email=mgr_email or None,
                password=password or None,
                actor=actor,
            )
            seen.add(email.lower())
            out.status = "created"
            out.email = email
            out.temporary_password = created.temporary_password
        except ValueError as e:
            out.error = str(e)
        except AppError as e:
            out.error = e.message
        results.append(out)

    created_n = sum(1 for r in results if r.status == "created")
    return UserImportOut(created=created_n, failed=len(results) - created_n, results=results)

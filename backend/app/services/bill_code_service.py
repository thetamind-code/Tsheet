"""Business logic for bill codes (superuser-maintained master data)."""
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ConflictError, NotFoundError
from app.models.bill_code import BillCodeOut
from app.dependencies import is_superuser
from app.gateway.errors import ForbiddenError
from app.repositories import bill_code_repo, organization_repo
from app.services import org_scope


def _out(row: dict) -> BillCodeOut:
    return BillCodeOut(**{**row, "is_active": bool(row["is_active"])})


def visible(row: dict, user: dict, allowed) -> bool:
    """The superuser sees all; an org admin their organization's codes; a manager only the codes they created."""
    if user["role"] == "manager":
        return row.get("created_by") == user["id"]
    return org_scope.row_allowed(row, allowed)


def list_bill_codes(db: Database, user: dict) -> list[BillCodeOut]:
    allowed = org_scope.allowed_orgs(db, user)
    return [_out(r) for r in bill_code_repo.list_bill_codes(db) if visible(r, user, allowed)]


def get_bill_code(db: Database, bill_code_id: str, user: dict) -> BillCodeOut:
    row = bill_code_repo.get_bill_code(db, bill_code_id)
    if not row:
        raise NotFoundError("Bill code not found.")
    return _out(row)


def project_prefix(project: dict) -> str:
    """Every bill code created for a project starts with BC-<project code>-, e.g. BC-PRJ-0001-DEV."""
    pc = (project.get("project_code") or "").strip()
    return f"BC-{pc}-" if pc else "BC-"


def locked_prefix(code: str, project: dict) -> Optional[str]:
    """The project-derived start of an existing code that must stay as it is: BC-<project code>- (or, for codes made
    before that rule, <project code>-). None when the code doesn't start with either."""
    pc = (project.get("project_code") or "").strip()
    if not pc:
        return None
    for pre in (f"BC-{pc}-", f"{pc}-"):
        if code.upper().startswith(pre.upper()):
            return code[: len(pre)]
    return None


def create_bill_code(
    db: Database, *, code: str, description: Optional[str], is_active: bool, bill_type: str = "billable",
    actor: Optional[dict] = None, organization_id: Optional[str] = None,
) -> BillCodeOut:
    if actor and actor["role"] == "manager":
        org_id = org_scope.acting_org(db, actor)
    else:
        org_id = org_scope.stamp_org(actor, organization_id) if actor else organization_id
    if org_id and not organization_repo.get_organization(db, org_id):
        raise NotFoundError("Organization not found.")
    code = code.strip()
    if not code:
        raise ConflictError("Bill code is required.")
    if bill_code_repo.get_by_code_ci(db, code):
        raise ConflictError(f"Bill code '{code}' already exists.")
    row = bill_code_repo.create_bill_code(
        db, code=code, description=(description or "").strip() or None, is_active=is_active,
        bill_type=bill_type, organization_id=org_id, created_by=actor["id"] if actor else None,
    )
    return _out(row)


def update_bill_code(
    db: Database,
    bill_code_id: str,
    *,
    code: Optional[str],
    description: Optional[str],
    is_active: Optional[bool],
    bill_type: Optional[str] = None,
    actor: Optional[dict] = None,
    organization_id: Optional[str] = None,
    set_organization: bool = False,
) -> BillCodeOut:
    existing = bill_code_repo.get_bill_code(db, bill_code_id)
    if not existing or (actor and not visible(existing, actor, org_scope.allowed_orgs(db, actor))):
        raise NotFoundError("Bill code not found.")
    fields: dict = {}
    if set_organization:
        if actor and not is_superuser(actor):
            raise ForbiddenError("Only the superuser can move a bill code to another organization.")
        if organization_id and not organization_repo.get_organization(db, organization_id):
            raise NotFoundError("Organization not found.")
        fields["organization_id"] = organization_id or None
    if code is not None:
        code = code.strip()
        if not code:
            raise ConflictError("Bill code can't be empty.")
        clash = bill_code_repo.get_by_code_ci(db, code)
        if clash and clash["id"] != bill_code_id:
            raise ConflictError(f"Bill code '{code}' already exists.")
        fields["code"] = code
    if description is not None:
        fields["description"] = description.strip() or None
    if is_active is not None:
        fields["is_active"] = is_active
    if bill_type is not None:
        fields["bill_type"] = bill_type
    return _out(bill_code_repo.update_bill_code(db, bill_code_id, fields))

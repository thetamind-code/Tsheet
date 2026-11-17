"""Business logic for organizations (superuser-maintained master data)."""
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.organization import OrganizationOut
from app.repositories import organization_repo


def derive_code(name: str) -> str:
    """A short code from the name: the initials of a multi-word name, the first letters of a single word
    ("Acme Corp" -> AC, "ABC" -> ABC, "Globex" -> GLOB)."""
    words = ["".join(c for c in w if c.isalnum()) for w in name.split()]
    words = [w for w in words if w]
    if not words:
        return "ORG"
    if len(words) == 1:
        return words[0][:4].upper()
    return "".join(w[0] for w in words)[:4].upper()


def unique_code(db: Database, base: str, exclude_id: Optional[str] = None) -> str:
    code, n = base, 1
    while True:
        clash = organization_repo.get_by_code_ci(db, code)
        if not clash or clash["id"] == exclude_id:
            return code
        n += 1
        code = f"{base}{n}"


def _clean_code(db: Database, code: str, exclude_id: Optional[str] = None) -> str:
    code = "".join(c for c in code.strip().upper() if c.isalnum())
    if not 2 <= len(code) <= 12:
        raise ConflictError("The organization code must be 2-12 letters or digits.")
    clash = organization_repo.get_by_code_ci(db, code)
    if clash and clash["id"] != exclude_id:
        raise ConflictError(f"Organization code '{code}' is already used by {clash['name']}.")
    return code


def _out(row: dict) -> OrganizationOut:
    return OrganizationOut(**{**row, "is_active": bool(row["is_active"]), "project_count": int(row["project_count"] or 0)})


def list_organizations(db: Database) -> list[OrganizationOut]:
    return [_out(r) for r in organization_repo.list_organizations(db)]


def list_for_admin(db: Database, admin: dict) -> list[OrganizationOut]:
    """The one organization an Admin is tied to (none until the superuser assigns one)."""
    org_id = admin.get("organization_id")
    row = organization_repo.get_organization(db, org_id) if org_id else None
    return [_out(row)] if row else []


def create_organization(db: Database, *, name: str, description: Optional[str], is_active: bool, code: Optional[str] = None) -> OrganizationOut:
    name = name.strip()
    if not name:
        raise ConflictError("Organization name is required.")
    if organization_repo.get_by_name_ci(db, name):
        raise ConflictError(f"Organization '{name}' already exists.")
    row = organization_repo.create_organization(
        db, name=name, description=(description or "").strip() or None, is_active=is_active,
        code=_clean_code(db, code) if (code or "").strip() else unique_code(db, derive_code(name)),
    )
    return _out(row)


def update_organization(
    db: Database,
    organization_id: str,
    *,
    name: Optional[str],
    description: Optional[str],
    is_active: Optional[bool],
    actor: dict,
    code: Optional[str] = None,
) -> OrganizationOut:
    if not organization_repo.get_organization(db, organization_id):
        raise NotFoundError("Organization not found.")
    if not (actor["role"] == "admin" and actor.get("is_superuser")):
        # An Admin edits only the organization the superuser tied them to, and
        # can't switch it active/inactive.
        if not actor.get("organization_id") or actor["organization_id"] != organization_id:
            raise ForbiddenError("You can only edit the organization you're assigned to.")
        if is_active is not None:
            raise ForbiddenError("Only the superuser can activate or deactivate an organization.")
        if name is not None:
            raise ForbiddenError("Only the superuser can rename an organization.")
        if code is not None:
            raise ForbiddenError("Only the superuser can change the organization code.")
    fields: dict = {}
    if name is not None:
        name = name.strip()
        if not name:
            raise ConflictError("Organization name can't be empty.")
        clash = organization_repo.get_by_name_ci(db, name)
        if clash and clash["id"] != organization_id:
            raise ConflictError(f"Organization '{name}' already exists.")
        fields["name"] = name
    if code is not None:
        fields["code"] = _clean_code(db, code, organization_id)  # existing project codes keep their old prefix
    if description is not None:
        fields["description"] = description.strip() or None
    if is_active is not None:
        fields["is_active"] = is_active
    return _out(organization_repo.update_organization(db, organization_id, fields))


def validate_for_project(db: Database, organization_id: str) -> None:
    """Raised when a project is pointed at a missing or inactive organization."""
    org = organization_repo.get_organization(db, organization_id)
    if not org:
        raise NotFoundError("Organization not found.")
    if not org["is_active"]:
        raise ConflictError(f"Organization '{org['name']}' is inactive.")

"""Business logic for organizations (superuser-maintained master data)."""
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.organization import OrganizationOut
from app.repositories import organization_repo


def _out(row: dict) -> OrganizationOut:
    return OrganizationOut(**{**row, "is_active": bool(row["is_active"]), "project_count": int(row["project_count"] or 0)})


def list_organizations(db: Database) -> list[OrganizationOut]:
    return [_out(r) for r in organization_repo.list_organizations(db)]


def list_for_admin(db: Database, admin: dict) -> list[OrganizationOut]:
    """The one organization an Admin is tied to (none until the superuser assigns one)."""
    org_id = admin.get("organization_id")
    row = organization_repo.get_organization(db, org_id) if org_id else None
    return [_out(row)] if row else []


def create_organization(db: Database, *, name: str, description: Optional[str], is_active: bool) -> OrganizationOut:
    name = name.strip()
    if not name:
        raise ConflictError("Organization name is required.")
    if organization_repo.get_by_name_ci(db, name):
        raise ConflictError(f"Organization '{name}' already exists.")
    row = organization_repo.create_organization(
        db, name=name, description=(description or "").strip() or None, is_active=is_active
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
    fields: dict = {}
    if name is not None:
        name = name.strip()
        if not name:
            raise ConflictError("Organization name can't be empty.")
        clash = organization_repo.get_by_name_ci(db, name)
        if clash and clash["id"] != organization_id:
            raise ConflictError(f"Organization '{name}' already exists.")
        fields["name"] = name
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

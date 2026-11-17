"""Organizations (master data). The superuser lists, creates and edits all of them
(including the active/inactive toggle). An Admin is tied to ONE organization by
the superuser and can edit that organization's name and description only.
No delete — deactivate instead."""
from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.dependencies import is_superuser, require_admin, require_superuser
from app.models.organization import OrganizationCreate, OrganizationOut, OrganizationUpdate
from app.services import organization_service

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("", response_model=list[OrganizationOut])
def list_organizations(
    mine: bool = Query(default=False, description="Admins: only the organization I'm tied to."),
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """The superuser reads the full list (it feeds the project and hierarchy dropdowns). An Admin
    always gets only the organization they are tied to, whatever `mine` says."""
    if not is_superuser(current_user):  # an admin only ever sees their own organization
        return organization_service.list_for_admin(db, current_user)
    return organization_service.list_organizations(db)


@router.post("", response_model=OrganizationOut, status_code=201)
def create_organization(
    payload: OrganizationCreate, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)
):
    return organization_service.create_organization(
        db, name=payload.name, description=payload.description, is_active=payload.is_active, code=payload.code
    )


@router.patch("/{organization_id}", response_model=OrganizationOut)
def update_organization(
    organization_id: str,
    payload: OrganizationUpdate,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    return organization_service.update_organization(
        db,
        organization_id,
        name=payload.name,
        description=payload.description,
        is_active=payload.is_active,
        code=payload.code,
        actor=current_user,
    )

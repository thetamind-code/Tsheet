"""
Superuser-only endpoints for custom roles: list, create one, bulk-import
from an .xlsx template, download that template, delete, and assign a role
to a user. See app/models/role.py for the concepts.

Mounted at /roles. Assigning a role to a user lives at /roles/assign/{user_id}
(rather than under /users) to keep the whole feature in this one router.
"""
from typing import Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response

from app.db.database import Database, get_db
from app.dependencies import is_superuser, require_admin, require_roles, require_superuser
from app.models.role import RoleAssign, RoleCreate, RoleImportOut, RoleOrganizationSet, RoleOut
from app.models.user import UserOut
from app.services import role_service

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("", response_model=list[RoleOut])
def list_roles(current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    return role_service.list_roles(db, current_user)


@router.post("", response_model=RoleOut, status_code=201)
def create_role(payload: RoleCreate, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    return role_service.create_role(db, name=payload.name, description=payload.description, base_role=payload.base_role,
        allow_admin=is_superuser(current_user), actor=current_user, organization_id=payload.organization_id,
    )


# Declared before any "/{role_id}" route.
@router.get("/next-code")
def next_position_code(
    organization_id: Optional[str] = Query(default=None),
    current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db),
):
    """The code a new position of that organization gets (the form shows it read-only)."""
    from app.repositories import role_repo
    from app.services import org_scope
    if current_user["role"] == "manager":
        organization_id = org_scope.acting_org(db, current_user)
    elif org_scope.scope_of(current_user) is not None:
        organization_id = org_scope.scope_of(current_user)
    return {"position_code": role_repo.next_position_code(db, organization_id)}


@router.patch("/{role_id}/organization", response_model=RoleOut)
def set_role_organization(
    role_id: str, payload: RoleOrganizationSet, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)
):
    """Superuser: give a role (e.g. one that isn't used anywhere yet) to an organization."""
    return role_service.set_organization(db, role_id, payload.organization_id)


# Fixed paths are declared before "/{role_id}" so they aren't read as a role id.
@router.get("/import-template")
def download_import_template(current_user: dict = Depends(require_roles("manager", "admin"))):
    return Response(
        content=role_service.build_template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="tsheet-role-import-template.xlsx"'},
    )


@router.post("/import", response_model=RoleImportOut)
def import_roles(
    file: UploadFile = File(...), current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    """Rows that fail validation are reported per row; valid ones are still created."""
    return role_service.import_roles(db, file.file.read(), allow_admin=is_superuser(current_user), actor=current_user)


@router.put("/assign/{user_id}", response_model=UserOut)
def assign_role(
    user_id: str, payload: RoleAssign, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)
):
    """Give a user a custom role (their access level becomes the role's
    base_role) or clear it with role_id: null."""
    return role_service.assign_role(db, user_id, payload.role_id, actor_is_superuser=is_superuser(current_user), actor=current_user)


@router.delete("/{role_id}", status_code=204)
def delete_role(role_id: str, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    role_service.delete_role(db, role_id, actor=current_user)

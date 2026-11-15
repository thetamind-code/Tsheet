"""Superuser-only endpoints for bill codes (master data): list, create, edit
(including the active/inactive toggle). No delete — deactivate instead."""
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.gateway.errors import ConflictError
from app.dependencies import is_superuser, require_admin, require_roles
from app.models.bill_code import BillCodeCreate, BillCodeOut, BillCodeUpdate
from app.repositories import project_bill_code_repo, project_repo
from app.services import bill_code_service, org_scope, project_bill_code_service

router = APIRouter(prefix="/bill-codes", tags=["bill-codes"])


@router.get("", response_model=list[BillCodeOut])
def list_bill_codes(current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    return bill_code_service.list_bill_codes(db, current_user)


# Declared before any "/{id}" route. Feeds the bill-code picker on the project
# form: active codes not yet on any project (plus, when editing a project,
# the ones already on that project).
@router.get("/available", response_model=list[BillCodeOut])
def list_available_bill_codes(
    project_id: Optional[str] = Query(default=None),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    rows = project_bill_code_repo.list_available(db, project_id)
    project = project_repo.get_by_id(db, project_id) if project_id else None
    if current_user["role"] == "manager":  # a manager picks from their own codes (plus ones already on the project)
        allowed = org_scope.allowed_orgs(db, current_user)
        rows = [r for r in rows if bill_code_service.visible(r, current_user, allowed)
                or (project_id and r.get("project_id") == project_id)]
        return [bill_code_service._out(r) for r in rows]
    if project and project.get("organization_id"):  # editing a project: only its own organization's codes
        rows = [r for r in rows if r.get("organization_id") in (None, project["organization_id"])] if is_superuser(current_user) \
            else [r for r in rows if r.get("organization_id") == project["organization_id"]]
    else:
        allowed = org_scope.allowed_orgs(db, current_user)
        rows = [r for r in rows if org_scope.row_allowed(r, allowed)]
    return [bill_code_service._out(r) for r in rows]


@router.post("", response_model=BillCodeOut, status_code=201)
def create_bill_code(
    payload: BillCodeCreate, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    if payload.project_id:  # check everything about the project BEFORE the code is created
        project_bill_code_service.check_can_map(db, current_user, payload.project_id)
        if not payload.is_active:
            raise ConflictError("An inactive bill code can't be mapped to a project. Activate it, or leave the project empty.")
    created = bill_code_service.create_bill_code(
        db, code=payload.code, description=payload.description, is_active=payload.is_active,
        bill_type=payload.bill_type, actor=current_user, organization_id=payload.organization_id,
    )
    if payload.project_id:
        project_bill_code_service.map_bill_code(db, created.id, payload.project_id, payload.bill_rate, current_user)
        return bill_code_service.get_bill_code(db, created.id, current_user)
    return created


@router.patch("/{bill_code_id}", response_model=BillCodeOut)
def update_bill_code(
    bill_code_id: str,
    payload: BillCodeUpdate,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    out = bill_code_service.update_bill_code(
        db, bill_code_id, code=payload.code, description=payload.description, is_active=payload.is_active,
        bill_type=payload.bill_type, actor=current_user,
        organization_id=payload.organization_id, set_organization="organization_id" in payload.model_fields_set,
    )
    if "project_id" in payload.model_fields_set:
        project_bill_code_service.map_bill_code(db, bill_code_id, payload.project_id, payload.bill_rate, current_user)
        return bill_code_service.get_bill_code(db, bill_code_id, current_user)
    return out

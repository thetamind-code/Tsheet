"""Setup assistant chat. The chat only converses and proposes; the browser creates things through the normal APIs.

Two project-scoped endpoints live here as well: creating a project position or a bill code FOR a project. Positions and
bill codes are shared master data (the normal endpoints are admin-only), so these let the project's own manager - and an
admin of its organization - add the ones that project needs, and nobody else: a manager of some other project is refused.
"""
from fastapi import APIRouter, Depends

from app.db.database import Database, get_db
from app.dependencies import require_roles
from app.gateway.errors import ConflictError
from app.models.bill_code import BillCodeCreate
from app.models.role import RoleCreate, RoleOut
from app.models.setup_assistant import SetupTurnIn, SetupTurnOut
from app.repositories import bill_code_repo, project_bill_code_repo
from app.services import role_service, setup_assistant_service

router = APIRouter(prefix="/setup-assistant", tags=["setup-assistant"])


@router.post("/turn", response_model=SetupTurnOut)
def turn(payload: SetupTurnIn, current_user: dict = Depends(require_roles("manager", "admin"))):
    return setup_assistant_service.turn(payload, current_user)


@router.post("/projects/{project_id}/positions", response_model=RoleOut, status_code=201)
def create_project_position(
    project_id: str, payload: RoleCreate, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    project = setup_assistant_service.require_project_owner(db, current_user, project_id)
    # Employee-level only, stamped with the project's organization and the creator (so the manager who made it sees it
    # on the Project Position page, exactly as if they had added it there).
    return role_service.create_role(
        db, name=payload.name, description=payload.description, base_role="employee", allow_admin=False,
        organization_id=project.get("organization_id"), actor=current_user,
    )


@router.post("/projects/{project_id}/bill-codes", status_code=201)
def create_project_bill_code(
    project_id: str, payload: BillCodeCreate, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    project = setup_assistant_service.require_project_owner(db, current_user, project_id)
    code = (payload.code or "").strip()
    if not code:
        raise ConflictError("Bill code is required.")
    pc = project.get("project_code")
    if pc and not code.upper().startswith("BC-"):
        code = f"BC-{pc}-{code}"  # same format as the Bill Codes page
    existing = bill_code_repo.get_by_code_ci(db, code)
    if existing:
        used = project_bill_code_repo.get_assignment_for_bill_code(db, existing["id"])
        if used and used.get("project_id") == project_id:
            where = f"it is already on this project ({used.get('project_name') or project.get('name')})"
        elif used:
            where = f"it is already assigned to the project “{used.get('project_name') or 'another project'}”"
        else:
            where = "it exists but isn't on any project yet (pick it from the project's bill code list instead of creating it)"
        raise ConflictError(f"The bill code “{code}” already exists: {where}. Please use a different code.")
    row = bill_code_repo.create_bill_code(
        db, code=code, description=(payload.description or "").strip() or None, is_active=True, bill_type=payload.bill_type,
        organization_id=project.get("organization_id"),  # same as the project's bill codes created by the project import
    )
    # Remember who made it: a manager sees the bill codes they created.
    db.execute_write("UPDATE bill_codes SET created_by = ? WHERE id = ?", (current_user["id"], row["id"]))
    return {"id": row["id"], "code": row["code"], "description": row.get("description"), "bill_type": row.get("bill_type"),
            "organization_id": project.get("organization_id")}

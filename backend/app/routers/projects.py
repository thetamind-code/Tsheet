from typing import Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response

from app.db.database import Database, get_db
from app.dependencies import get_current_user, is_admin, require_admin, require_feature, require_roles
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.project import (
    ProjectApprovalLevelOut, ProjectApprovalLevelsSet, ProjectBillCodeOut, ProjectBillCodesSet, ProjectCreate, ProjectImportOut, ProjectOut,
    ProjectUpdate,
)
from app.repositories import assignment_repo, project_repo, user_repo
from app.services import approval_service, org_scope, organization_service, org_membership_service, project_bill_code_service, project_import_service

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
def list_projects(
    status: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    mine: bool = Query(default=False, description="Only projects the caller manages or is a member of"),
    history: bool = Query(
        default=False,
        description="With mine=true, also include projects the caller has logged time against previously, even if no longer assigned",
    ),
    current_user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    is_plain_manager = current_user["role"] == "manager" and not is_admin(current_user)
    # A manager only ever sees the projects they manage (never another manager's); `mine` is the timesheet view,
    # which also lists projects the caller is a member of.
    member_id = current_user["id"] if mine else None
    managed_by = current_user["id"] if (is_plain_manager and not mine) else None
    projects = project_repo.list_projects(db, status=status, search=search, member_id=member_id, include_history=history, managed_by=managed_by)
    scope = org_scope.scope_of(current_user)  # org admins only see their own organization's projects
    return projects if scope is None else [p for p in projects if p.get("organization_id") == scope]


# Fixed paths are declared before "/{project_id}" so they aren't read as a project id.
@router.get("/next-code")
def next_project_code(
    organization_id: Optional[str] = Query(default=None),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """The code the next project of that organization gets (the form shows it read-only). Project codes are
    always generated: PRJ-<organization code>-0001."""
    if current_user["role"] == "manager":
        organization_id = org_scope.acting_org(db, current_user)
    elif org_scope.scope_of(current_user) is not None:
        organization_id = org_scope.scope_of(current_user)
    return {"project_code": project_repo.next_project_code(db, organization_id)}



@router.get("/import-template", dependencies=[Depends(require_feature("project_import"))])
def download_import_template(
    format: str = Query(default="xlsx", pattern="^(xlsx|csv)$"),
    current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db),
):
    if format == "csv":
        return Response(
            content=project_import_service.build_template_csv(), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="tsheet-project-import-template.csv"'},
        )
    return Response(
        content=project_import_service.build_template(db, current_user),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="tsheet-project-import-template.xlsx"'},
    )


@router.post("/import", response_model=ProjectImportOut, dependencies=[Depends(require_feature("project_import"))])
def import_projects(
    file: UploadFile = File(...), current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    """Valid projects are created even when other rows fail; bill-code rows are optional and never block a project."""
    return project_import_service.import_projects(db, file.file.read(), current_user=current_user)


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(
    payload: ProjectCreate,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    if current_user["role"] == "manager":  # a manager's project goes in their own organization, under themselves
        if payload.organization_id or (payload.manager_id and payload.manager_id != current_user["id"]):
            raise ForbiddenError("Only an Admin can choose a project's organization or manager.")
        payload.organization_id = org_scope.acting_org(db, current_user)
        payload.manager_id = None
    # Bill codes (and their per-project rates) are superuser-managed master
    # data. Validated BEFORE the project is created so a bad/duplicate code
    # fails the whole request with nothing half-created.
    if payload.bill_codes:
        project_bill_code_service.validate(db, payload.bill_codes, actor=current_user, organization_id=payload.organization_id)
    scope = org_scope.scope_of(current_user)
    if scope is not None:  # an org admin creates projects only inside their own organization
        org_scope.ensure_org(current_user, payload.organization_id)
    if payload.organization_id:
        organization_service.validate_for_project(db, payload.organization_id)
    if payload.organization_id:
        org_membership_service.check_can_manage_project_in(
            db, user_repo.get_by_id(db, payload.manager_id or current_user["id"]), payload.organization_id
        )
    project = project_repo.create_project(
        db,
        organization_id=payload.organization_id,
        project_code=None,  # always generated from the organization's code
        name=payload.name,
        client_name=payload.client_name,
        manager_id=payload.manager_id or current_user["id"],
        status=payload.status,
        start_date=payload.start_date,
        end_date=payload.end_date,
        bill_hours=payload.bill_hours,
        member_ids=payload.member_ids,
    )
    if payload.bill_codes:
        project_bill_code_service.set_for_project(db, project["id"], payload.bill_codes, current_user)
    return project


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    if current_user["role"] == "manager" and not is_admin(current_user) and project.get("manager_id") != current_user["id"]:
        raise NotFoundError("Project not found.")  # another manager's project
    return project


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    # `exclude_unset=True` already gives us exactly the fields the caller
    # explicitly sent (present as a JSON key, whether the value is a real
    # value or null) — filtering out `None` here on top of that used to
    # silently ignore a deliberate "clear this" (client_name, start_date,
    # end_date, or manager_id — see ProjectAssignmentPage's "no manager"
    # option), so an explicit null is kept and passed straight through to
    # project_repo.update_project, which already builds its SET clause
    # generically and handles a None value as SQL NULL correctly (manager_id
    # is nullable — ON DELETE SET NULL — precisely to support this).
    fields = payload.model_dump(exclude_unset=True)
    if fields.get("bill_hours") is None:
        fields.pop("bill_hours", None)  # bill hours can be changed, not cleared
    fields.pop("project_code", None)  # read-only: a project keeps the code it was given
    # Every other field here stays manager-editable as before. Reassigning
    # (or unassigning) who manages the project is the one piece the
    # Superuser feature carved out as superuser-exclusive — but only block
    # it when it's an actual change, since the regular Edit form always
    # resubmits the current manager_id alongside the fields a manager IS
    # allowed to touch.
    if "manager_id" in fields and fields["manager_id"] != project.get("manager_id") and not is_admin(current_user):
        raise ForbiddenError("Reassigning a project's manager is an Admin-only action.")
    # Moving a project between organizations is superuser-only; like the
    # manager, only an actual change is blocked (the edit form resubmits it).
    if "organization_id" in fields and fields["organization_id"] != project.get("organization_id"):
        org_scope.ensure_org(current_user, fields["organization_id"])  # an org admin can't move a project out of their org
        if not is_admin(current_user):
            raise ForbiddenError("Changing a project's organization is an Admin-only action.")
        if fields["organization_id"]:
            organization_service.validate_for_project(db, fields["organization_id"])
    # An admin / manager belongs to one organization: re-check the resulting manager + organization pair.
    new_org = fields["organization_id"] if "organization_id" in fields else project.get("organization_id")
    new_mgr = fields["manager_id"] if "manager_id" in fields else project.get("manager_id")
    if new_org and new_mgr and ("organization_id" in fields or "manager_id" in fields):
        org_membership_service.check_can_manage_project_in(db, user_repo.get_by_id(db, new_mgr), new_org, project_id=project_id)
    # An assignment's end date must stay before the project's end date, so the
    # project can't be moved to end on or before an existing assignment's end.
    new_end = fields.get("end_date")
    if new_end:
        latest = assignment_repo.latest_end_for_project(db, project_id)
        if latest and str(latest)[:10] >= str(new_end)[:10]:
            raise ConflictError(
                f"An existing assignment on this project runs until {latest}; the project's end date must be after that."
            )
    return project_repo.update_project(db, project_id, fields)


@router.get("/{project_id}/bill-codes", response_model=list[ProjectBillCodeOut])
def list_project_bill_codes(
    project_id: str, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    if not is_admin(current_user) and project.get("manager_id") != current_user["id"]:
        raise ForbiddenError("Only the project's manager can see its bill codes.")
    return project_bill_code_service.list_for_project(db, project_id)


@router.put("/{project_id}/bill-codes", response_model=list[ProjectBillCodeOut])
def set_project_bill_codes(
    project_id: str,
    payload: ProjectBillCodesSet,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Admins, or the manager of this project, replace its bill codes (and rates)."""
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    if not is_admin(current_user) and project.get("manager_id") != current_user["id"]:
        raise ForbiddenError("Only the project's manager can change its bill codes.")
    return project_bill_code_service.set_for_project(db, project_id, payload.bill_codes, current_user)


@router.get("/{project_id}/approvers", response_model=list[ProjectApprovalLevelOut])
def get_project_approvers(
    project_id: str, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    """The project's approval hierarchy: Level 1, Level 2, ... each with the people who can approve at that level."""
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    if not is_admin(current_user) and project.get("manager_id") != current_user["id"]:
        raise ForbiddenError("Only the project's manager can see its approvers.")
    return approval_service.get_config(db, project_id)


@router.put("/{project_id}/approvers", response_model=list[ProjectApprovalLevelOut])
def set_project_approvers(
    project_id: str,
    payload: ProjectApprovalLevelsSet,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Admins, or the manager (owner) of this project, replace its approval hierarchy. An empty list means the
    employee's reporting manager approves this project's hours, as before. Timesheets already submitted keep
    the approvers they were submitted with."""
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    if not is_admin(current_user) and project.get("manager_id") != current_user["id"]:
        raise ForbiddenError("Only the project's manager can change its approvers.")
    return approval_service.set_config(db, project, [lv.user_ids for lv in payload.levels], current_user)


@router.get("/{project_id}/members")
def list_members(project_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    return project_repo.list_members(db, project_id)


@router.post("/{project_id}/members/{user_id}", status_code=204)
def add_member(
    project_id: str,
    user_id: str,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Managers assign employees onto their own projects here — unchanged
    from before the Superuser feature. Superuser-only is the separate
    project-*manager* reassignment (see users.update_role's usage on the
    Superuser landing page and projects.update_project's manager_id)."""
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(current_user, project)
    org_scope.ensure_user(db, current_user, user_id)
    project_repo.add_member(db, project_id, user_id)


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(
    project_id: str,
    user_id: str,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    project = project_repo.get_by_id(db, project_id)
    if project:
        org_scope.ensure_project(current_user, project)
    project_repo.remove_member(db, project_id, user_id)

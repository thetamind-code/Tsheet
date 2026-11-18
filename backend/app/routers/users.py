from typing import Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response

from app.core.security import verify_password, hash_password, utcnow_iso
from app.db.database import Database, get_db
from app.dependencies import get_current_user, is_admin, is_superuser, require_roles, require_admin, require_superuser
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError, UnauthorizedError
from app.models.common import Message
from app.models.user import (
    AdminUserUpdate,
    AssignManager,
    ActiveIn,
    AdminPasswordReset,
    ChangePassword,
    PasswordResetOut,
    UserCreate,
    UserCreatedOut,
    UserImportOut,
    UserOut,
    UserRoleUpdate,
    AssignOrganization,
    UserUpdate,
)
from app.repositories import organization_repo, user_repo
from app.services import licensing_service, org_membership_service, org_scope, user_import_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(
    role: Optional[str] = Query(default=None),
    unassigned: bool = Query(default=False, description="Only users with no manager assigned yet"),
    unassigned_project: bool = Query(
        default=False, description="Only users not currently a member of any project"
    ),
    organization_id: Optional[str] = Query(default=None, description="Only people who belong to this organization"),
    removed: bool = Query(default=False, description="List the removed (and archived) users instead (admins only)"),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    if removed and not is_admin(current_user):
        raise ForbiddenError("You don't have permission to perform this action.")
    users = user_repo.list_users(db, role=role, unassigned=unassigned, unassigned_project=unassigned_project, removed=removed)
    visible = org_scope.visible_user_ids(db, current_user)
    if visible is not None:
        users = [u for u in users if u["id"] in visible]
    if organization_id:
        in_org = org_scope.org_user_ids(db, organization_id)
        users = [u for u in users if u["id"] in in_org]
    return users


@router.post("", response_model=UserCreatedOut, status_code=201)
def create_user(payload: UserCreate, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Create one account (superuser, or an org Admin for their own organization). Who the person reports to is
    required, and can be a Manager or an Admin. A license seat is assigned only when assign_license is set
    (and a valid license with a free seat exists); otherwise that stays on the Activation Codes page."""
    if payload.role == "admin" and not is_superuser(current_user):
        raise ForbiddenError("Only the superuser can create an Admin.")
    out = user_import_service.create_user(
        db,
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        manager_id=payload.manager_id,
        password=payload.password,
        actor=current_user,
        organization_id=payload.organization_id,
    )
    if payload.assign_license:
        ok, msg = licensing_service.assign_new_user_seat(db, out.user.id, current_user)
        out.license_assigned, out.license_message = ok, msg
    return out


# Declared before "/{user_id}" below so "import-template" isn't read as a user id.
@router.get("/import-template")
def download_import_template(
    format: str = Query(default="xlsx", pattern="^(xlsx|csv)$"),
    current_user: dict = Depends(require_admin),
):
    if format == "csv":
        return Response(
            content=user_import_service.build_template_csv(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="tsheet-user-import-template.csv"'},
        )
    return Response(
        content=user_import_service.build_template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="tsheet-user-import-template.xlsx"'},
    )


@router.post("/import", response_model=UserImportOut)
def import_users(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Bulk-create accounts from the .xlsx or .csv template. Rows that fail
    validation are reported per row; the valid ones are still created."""
    return user_import_service.import_users(db, file.file.read(), actor=current_user)


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: str, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    if current_user["id"] != user_id:
        org_scope.ensure_user(db, current_user, user_id)
    if current_user["id"] != user_id and current_user["role"] not in ("manager", "admin"):
        raise UnauthorizedError("You can only view your own profile.")

    user = user_repo.get_by_id(db, user_id)
    if not user:
        raise NotFoundError("User not found.")
    return user


@router.patch("/me", response_model=UserOut)
def update_me(payload: UserUpdate, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    fields = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    return user_repo.update_user(db, current_user["id"], fields)


@router.patch("/{user_id}/active", response_model=UserOut)
def set_active(user_id: str, payload: ActiveIn, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Enable or disable an account. A disabled person can't sign in and any open session stops working, but
    nothing is deleted. The superuser can do it for anyone; an org admin for people of their own organization
    (not other admins). Nobody can disable their own account or the superuser's."""
    target = user_repo.get_by_id(db, user_id)
    org_scope.ensure_user(db, current_user, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target.get("removed_at"):
        raise ConflictError("This user has been removed.")
    if target["id"] == current_user["id"]:
        raise ConflictError("You can't disable your own account.")
    if target.get("is_superuser"):
        raise ForbiddenError("The superuser account can't be disabled.")
    if target["role"] == "admin" and not is_superuser(current_user):
        raise ForbiddenError("Only the superuser can enable or disable an Admin.")
    db.execute_write("UPDATE users SET is_active = ? WHERE id = ?", (1 if payload.is_active else 0, user_id))
    if not payload.is_active:
        db.execute_write("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))
    db.commit()
    return user_repo.get_by_id(db, user_id)


def _removable(db: Database, current_user: dict, user_id: str) -> dict:
    target = user_repo.get_by_id(db, user_id)
    org_scope.ensure_user(db, current_user, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target["id"] == current_user["id"]:
        raise ConflictError("You can't remove your own account.")
    if target.get("is_superuser"):
        raise ForbiddenError("The superuser account can't be removed.")
    if target["role"] == "admin" and not is_superuser(current_user):
        raise ForbiddenError("Only the Product Administrator can remove an Organization Administrator.")
    return target


@router.post("/{user_id}/remove", response_model=UserOut)
def remove_user(user_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Remove a person from the organization: they can no longer sign in, their license seat is released and
    they move to the "Removed users" list. Nothing is deleted. Their direct reports must be reassigned first."""
    target = _removable(db, current_user, user_id)
    if target.get("removed_at"):
        raise ConflictError("This user is already removed.")
    reports = int((db.fetch_one("SELECT COUNT(*) AS c FROM users WHERE manager_id = ? AND removed_at IS NULL", (user_id,)) or {"c": 0})["c"])
    if reports:
        raise ConflictError(f"{target['full_name']} still has {reports} direct report{'s' if reports != 1 else ''}. "
                            "Change who they report to first, then remove this user.")
    now = utcnow_iso()
    db.execute_write("UPDATE users SET is_active = 0, removed_at = ?, removed_by = ?, updated_at = ? WHERE id = ?",
                     (now, current_user["id"], now, user_id))
    db.execute_write("DELETE FROM license_code_assignments WHERE user_id = ?", (user_id,))
    db.execute_write("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))
    db.commit()
    return user_repo.get_by_id(db, user_id)


@router.post("/{user_id}/restore", response_model=UserOut)
def restore_user(user_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Undo a removal (not possible once archived). The person has to be given a license seat again."""
    target = _removable(db, current_user, user_id)
    if not target.get("removed_at"):
        raise ConflictError("This user isn't removed.")
    if target.get("archived_at"):
        raise ConflictError("This user is archived and queued for data purging, so they can't be restored.")
    db.execute_write("UPDATE users SET is_active = 1, removed_at = NULL, removed_by = NULL, updated_at = ? WHERE id = ?",
                     (utcnow_iso(), user_id))
    db.commit()
    return user_repo.get_by_id(db, user_id)


@router.post("/{user_id}/archive", response_model=UserOut)
def archive_user(user_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Archive a removed user: marks them for the data-purging job (purge_status = 'pending'). Only marks; the
    purge job itself does the deleting later."""
    target = _removable(db, current_user, user_id)
    if not target.get("removed_at"):
        raise ConflictError("Remove this user first; only removed users can be archived.")
    if target.get("archived_at"):
        raise ConflictError("This user is already archived.")
    now = utcnow_iso()
    db.execute_write("UPDATE users SET archived_at = ?, archived_by = ?, purge_status = 'pending', updated_at = ? WHERE id = ?",
                     (now, current_user["id"], now, user_id))
    db.commit()
    return user_repo.get_by_id(db, user_id)


def _deletable(db: Database, current_user: dict, user_id: str) -> dict:
    target = user_repo.get_by_id(db, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target["id"] == current_user["id"] or target.get("is_superuser"):
        raise ForbiddenError("The superuser account can't be deleted.")
    return target


@router.get("/{user_id}/delete-impact")
def delete_impact(user_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    """What deleting this account would remove or detach, shown before the superuser confirms."""
    target = _deletable(db, current_user, user_id)
    n = lambda sql: int((db.fetch_one(sql, (user_id,)) or {"c": 0})["c"])
    return {
        "name": target["full_name"], "email": target["email"],
        "timesheets": n("SELECT COUNT(*) AS c FROM timesheets WHERE user_id = ?"),
        "approved_timesheets": n("SELECT COUNT(*) AS c FROM timesheets WHERE user_id = ? AND status IN ('submitted', 'approved')"),
        "leaves": n("SELECT COUNT(*) AS c FROM leaves WHERE user_id = ?"),
        "assignments": n("SELECT COUNT(*) AS c FROM project_assignments WHERE user_id = ?"),
        "direct_reports": n("SELECT COUNT(*) AS c FROM users WHERE manager_id = ?"),
        "projects_managed": n("SELECT COUNT(*) AS c FROM projects WHERE manager_id = ?"),
        "tasks_owned": n("SELECT COUNT(*) AS c FROM project_tasks WHERE owner_id = ?"),
    }


@router.delete("/{user_id}", response_model=Message)
def delete_user(user_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    """Permanently delete an account (superuser only). Their timesheets, leaves, assignments, memberships and
    sessions go with it; people who reported to them are left with no manager, and projects/tasks they managed
    or owned are left unassigned."""
    target = _deletable(db, current_user, user_id)
    db.execute_write("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    return Message(message=f"Deleted {target['full_name']}.")


@router.post("/{user_id}/reset-password", response_model=PasswordResetOut)
def reset_user_password(
    user_id: str,
    payload: AdminPasswordReset,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Set a new password for a user (their own account has the normal change-password flow). The superuser can
    reset anyone; an org Admin can reset Managers and Employees of their own organization, but not other Admins
    and never the superuser."""
    from app.services.user_import_service import generate_temp_password
    org_scope.ensure_user(db, current_user, user_id)
    target = user_repo.get_by_id(db, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target.get("is_superuser"):
        raise ForbiddenError("The superuser account's password can't be reset here.")
    if target["role"] == "admin" and not is_superuser(current_user) and target["id"] != current_user["id"]:
        raise ForbiddenError("Only the superuser can reset an Admin's password.")
    if target["id"] == current_user["id"]:
        raise ConflictError("Use Change password for your own account.")
    if target.get("auth_provider", "local") != "local":
        raise ConflictError("This account signs in with Google, Microsoft or Apple and has no password to reset.")
    generated = payload.new_password is None
    password = generate_temp_password() if generated else payload.new_password
    user_repo.update_password(db, target["id"], hash_password(password))
    db.commit()
    return PasswordResetOut(message=f"Password reset for {target['full_name']}.",
                            temporary_password=password if generated else None)


@router.patch("/{user_id}", response_model=UserOut)
def edit_user(
    user_id: str,
    payload: AdminUserUpdate,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Edit a user's name and email after they've been created. An org admin can only edit people of their own
    organization; editing an Admin account is superuser-only; the superuser account is never editable here."""
    target = user_repo.get_by_id(db, user_id)
    org_scope.ensure_user(db, current_user, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target.get("is_superuser"):
        raise ForbiddenError("The superuser account can't be edited here.")
    if target["role"] == "admin" and not is_superuser(current_user) and target["id"] != current_user["id"]:
        raise ForbiddenError("Only the superuser can edit an Admin.")
    fields: dict = {}
    if payload.full_name is not None:
        name = payload.full_name.strip()
        if not name:
            raise ConflictError("Name can't be empty.")
        fields["full_name"] = name
    if payload.email is not None:
        email = str(payload.email).strip()
        if email.lower() != target["email"].lower():
            if target.get("auth_provider", "local") != "local":
                raise ConflictError("This account signs in with Google, Microsoft or Apple, so its email can't be changed.")
            other = user_repo.get_by_email_ci(db, email)
            if other and other["id"] != user_id:
                raise ConflictError("An account with this email already exists.")
            fields["email"] = email
    return user_repo.update_user(db, user_id, fields)


def _validate_reporting_line(db: Database, target: dict, manager_id: str) -> None:
    """Who someone can report to. Employees AND managers can have a manager (so a
    manager's submitted timesheet goes to the manager they report to), but the
    chain must stay a tree: no reporting to yourself, only to a manager/admin
    account (never the superuser), and never to someone who already reports to
    you, directly or further down."""
    if manager_id == target["id"]:
        raise ConflictError("A user can't report to themselves.")
    boss = user_repo.get_by_id(db, manager_id)
    if not boss:
        raise NotFoundError("That manager doesn't exist.")
    if boss["role"] not in ("manager", "admin") or boss.get("is_superuser"):
        raise ConflictError("Users can only report to a Manager.")
    seen = set()
    cursor = boss
    while cursor and cursor.get("manager_id") and cursor["id"] not in seen:
        seen.add(cursor["id"])
        if cursor["manager_id"] == target["id"]:
            raise ConflictError(f"{boss['full_name']} already reports to {target['full_name']} (directly or indirectly).")
        cursor = user_repo.get_by_id(db, cursor["manager_id"])
    org_membership_service.check_reporting_line(db, target, boss)


@router.patch("/{user_id}/manager", response_model=UserOut)
def assign_manager(
    user_id: str,
    payload: AssignManager,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Set (or clear, with manager_id: null) who this user reports to — used
    to claim an unassigned employee onto a manager's team so their
    timesheets start showing up in that manager's approval queue.

    Claiming someone who currently has NO manager stays open to any
    manager/admin (that's the "Add to my team" flow on the Team
    Timesheets page). But MOVING someone who's already assigned — to a
    different manager, or clearing them back to unassigned — is
    superuser-only, the same carve-out as project-manager reassignment
    (see projects.update_project): otherwise any manager could silently
    poach another manager's employee just by calling this endpoint with
    their own id."""
    target = user_repo.get_by_id(db, user_id)
    org_scope.ensure_user(db, current_user, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target.get("manager_id") and payload.manager_id != target.get("manager_id") and not is_admin(current_user):
        raise ForbiddenError("Reassigning an already-assigned employee's manager is an Admin-only action.")
    if payload.manager_id:
        _validate_reporting_line(db, target, payload.manager_id)
    return user_repo.update_user(db, user_id, {"manager_id": payload.manager_id})


@router.patch("/{user_id}/organization", response_model=UserOut)
def assign_organization(
    user_id: str,
    payload: AssignOrganization,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    """Tie an Admin to the one organization they manage (or clear it with
    organization_id: null). Superuser-only. The Admin can then add/edit that
    organization's details and no other."""
    target = user_repo.get_by_id(db, user_id)
    org_scope.ensure_user(db, current_user, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target["role"] != "admin" or target.get("is_superuser"):
        raise ConflictError("Only Admin accounts are tied to an organization.")
    if payload.organization_id and not organization_repo.get_organization(db, payload.organization_id):
        raise NotFoundError("Organization not found.")
    org_membership_service.check_admin_org_change(db, target, payload.organization_id)
    return user_repo.update_user(db, user_id, {"organization_id": payload.organization_id})


@router.patch("/{user_id}/role", response_model=UserOut)
def update_role(
    user_id: str,
    payload: UserRoleUpdate,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Set a user's access level (employee / manager / admin). Admins can
    switch people between employee and manager; granting or revoking admin
    is superuser-only, and the superuser account itself can never be changed.
    This is separate from `manager_id` (who someone reports to), which
    `assign_manager` above already handles."""
    target = user_repo.get_by_id(db, user_id)
    org_scope.ensure_user(db, current_user, user_id)
    if not target:
        raise NotFoundError("User not found.")
    if target["role"] == "admin" and target.get("is_superuser"):
        raise ForbiddenError("The superuser account can't be changed.")
    touches_admin = payload.role == "admin" or target["role"] == "admin"
    if touches_admin and not is_superuser(current_user):
        raise ForbiddenError("Only the superuser can grant or remove Admin access.")
    fields = {"role": payload.role}
    # Leaving the Admin role also ends their organization tie.
    if target["role"] == "admin" and payload.role != "admin" and target.get("organization_id"):
        fields["organization_id"] = None
    # Changing the access level directly detaches any custom role label (its
    # base_role may no longer match). `get` keeps this safe on a database
    # that hasn't had scripts/migrate_roles.py run yet (no role_id column).
    if target.get("role_id"):
        fields["role_id"] = None
    return user_repo.update_user(db, user_id, fields)


@router.post("/me/change-password", response_model=Message)
def change_password(payload: ChangePassword, current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    if not current_user["hashed_password"] or not verify_password(payload.current_password, current_user["hashed_password"]):
        raise UnauthorizedError("Current password is incorrect.")
    user_repo.update_password(db, current_user["id"], hash_password(payload.new_password))
    return Message(message="Password updated.")

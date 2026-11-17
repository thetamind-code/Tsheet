"""
Attaching bill codes (with project-specific rates) to a project.

Rules enforced here (and the "one project per bill code" rule again by the
UNIQUE key on project_bill_codes.bill_code_id, so a race can't slip past):
  * a bill code can belong to at most ONE project;
  * only ACTIVE bill codes can be newly attached (one already on the project
    may stay, and keep its rate, even if it's later deactivated);
  * no duplicates in a request; the rate must be >= 0.
"""
from app.db.database import Database
from app.gateway.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.project import ProjectBillCodeIn, ProjectBillCodeOut
from app.services import org_scope, role_service
from app.repositories import assignment_repo, bill_code_repo, project_bill_code_repo, project_repo, role_repo


def _out(row: dict) -> ProjectBillCodeOut:
    return ProjectBillCodeOut(
        bill_code_id=row["bill_code_id"],
        code=row["code"],
        description=row.get("description"),
        is_active=bool(row["is_active"]),
        bill_type=row.get("bill_type") or "billable",
        bill_rate=float(row["bill_rate"]),
        role_id=row.get("role_id"),
        role_name=row.get("role_name"),
        overtime_enabled=bool(row.get("overtime_enabled")),
        overtime_percent=float(row["overtime_percent"]) if row.get("overtime_percent") is not None else None,
        overtime_rate=(round(float(row["bill_rate"]) * float(row["overtime_percent"]) / 100, 2)
                       if row.get("overtime_enabled") and row.get("overtime_percent") is not None else None),
    )


def list_for_project(db: Database, project_id: str) -> list[ProjectBillCodeOut]:
    return [_out(r) for r in project_bill_code_repo.list_for_project(db, project_id)]


def validate(
    db: Database, items: list[ProjectBillCodeIn], project_id: str | None = None, actor: dict | None = None,
    organization_id: str | None = None,
) -> None:
    """Raises on the first problem. `project_id` is the project being edited
    (None when creating), so its own current codes aren't treated as taken."""
    seen: set[str] = set()
    seen_roles: set[str] = set()
    project = project_repo.get_by_id(db, project_id) if project_id else None
    project_org = (project.get("organization_id") if project else None) or organization_id
    allowed = org_scope.allowed_orgs(db, actor) if actor else None

    def _check_org(row: dict, what: str) -> None:
        """A bill code / role that belongs to one organization can only be used on that organization's projects."""
        if project_org and row.get("organization_id") and row["organization_id"] != project_org:
            raise ConflictError(f"{what} belongs to another organization and can't be used on this project.")

    in_set = {i.bill_code_id for i in items}
    for item in items:
        if item.overtime_enabled and item.overtime_percent is None:
            raise ConflictError("Enter the overtime percentage for every bill code that has overtime enabled.")
        if item.role_id:
            if item.role_id in seen_roles:
                raise ConflictError("Each project role can be mapped to only one bill code on a project.")
            seen_roles.add(item.role_id)
            role = role_repo.get_role(db, item.role_id)
            if not role:
                raise NotFoundError("A selected project role no longer exists.")
            if actor and actor["role"] == "manager":
                if not role_service.can_see_role(db, actor, item.role_id):
                    raise NotFoundError("A selected project role no longer exists.")
            elif not org_scope.row_allowed(role, allowed):
                raise NotFoundError("A selected project role no longer exists.")
            _check_org(role, f"Project role '{role['name']}'")
        if item.bill_code_id in seen:
            raise ConflictError("The same bill code was added more than once.")
        seen.add(item.bill_code_id)
        bc = bill_code_repo.get_bill_code(db, item.bill_code_id)
        if not bc:
            raise NotFoundError("A selected bill code no longer exists.")
        if not org_scope.row_allowed(bc, allowed):
            raise NotFoundError("A selected bill code no longer exists.")
        if actor and actor["role"] == "manager" and bc.get("created_by") != actor["id"]:
            on_this = project_bill_code_repo.get_assignment_for_bill_code(db, item.bill_code_id)
            if not (on_this and on_this["project_id"] == project_id):  # only your own codes, or ones already on this project
                raise NotFoundError("A selected bill code no longer exists.")
        _check_org(bc, f"Bill code '{bc['code']}'")
        taken = project_bill_code_repo.get_assignment_for_bill_code(db, item.bill_code_id)
        if taken and taken["project_id"] != project_id:
            raise ConflictError(
                f"Bill code '{bc['code']}' is already assigned to project '{taken['project_name']}' — "
                "a bill code can only belong to one project."
            )
        if not taken and not bc["is_active"]:
            raise ConflictError(f"Bill code '{bc['code']}' is inactive and can't be assigned.")


def set_for_project(
    db: Database, project_id: str, items: list[ProjectBillCodeIn], actor: dict | None = None
) -> list[ProjectBillCodeOut]:
    """Makes the project's bill codes exactly `items`: adds new ones, updates
    rates, removes the rest."""
    validate(db, items, project_id, actor)
    current = {r["bill_code_id"] for r in project_bill_code_repo.list_for_project(db, project_id)}
    wanted = {i.bill_code_id for i in items}
    # Existing assignments snapshot their bill code, so one that's in use can't be dropped.
    for bill_code_id in current - wanted:
        if assignment_repo.count_for_project_bill_code(db, project_id, bill_code_id):
            bc = bill_code_repo.get_bill_code(db, bill_code_id)
            raise ConflictError(
                f"Bill code '{bc['code']}' is used by existing assignments on this project, so it can't be removed."
            )
    for bill_code_id in current - wanted:
        project_bill_code_repo.remove(db, project_id=project_id, bill_code_id=bill_code_id)
    # Free every role mapping first so roles can move between codes without
    # tripping the (project, role) unique key mid-update.
    for item in items:
        if item.bill_code_id in current:
            project_bill_code_repo.update_rate(
                db, project_id=project_id, bill_code_id=item.bill_code_id, bill_rate=item.bill_rate, role_id=None
            )
    for item in items:
        if item.bill_code_id in current:
            project_bill_code_repo.update_rate(
                db, project_id=project_id, bill_code_id=item.bill_code_id, bill_rate=item.bill_rate, role_id=item.role_id,
                overtime_enabled=item.overtime_enabled, overtime_percent=item.overtime_percent if item.overtime_enabled else None,
            )
        else:
            project_bill_code_repo.add(
                db, project_id=project_id, bill_code_id=item.bill_code_id, bill_rate=item.bill_rate, role_id=item.role_id,
                overtime_enabled=item.overtime_enabled, overtime_percent=item.overtime_percent if item.overtime_enabled else None,
            )
    # A code / role with no organization yet joins the project's organization the first time it's used.
    project = project_repo.get_by_id(db, project_id)
    if project and project.get("organization_id"):
        org = project["organization_id"]
        for item in items:
            db.execute_write("UPDATE bill_codes SET organization_id = ? WHERE id = ? AND organization_id IS NULL", (org, item.bill_code_id))
            if item.role_id:
                db.execute_write("UPDATE roles SET organization_id = ? WHERE id = ? AND organization_id IS NULL", (org, item.role_id))
    return list_for_project(db, project_id)


def _ensure_can_manage(db: Database, actor: dict, project: dict) -> None:
    org_scope.ensure_project(actor, project)
    if actor["role"] != "admin" and not actor.get("is_superuser") and project.get("manager_id") != actor["id"]:
        raise ForbiddenError("Only the project's manager can map bill codes to it.")


def check_can_map(db: Database, actor: dict, project_id: str) -> dict:
    """Raises unless `actor` may put bill codes on that project (an admin of its organization, or its manager)."""
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    _ensure_can_manage(db, actor, project)
    return project


def map_bill_code(
    db: Database, bill_code_id: str, project_id: str | None, bill_rate: float | None, actor: dict
) -> None:
    """Put one bill code on a project (moving it off its current project), or take it off (project_id None).
    A code that existing assignments already use can't leave its project."""
    current = project_bill_code_repo.get_assignment_for_bill_code(db, bill_code_id)
    if current and current["project_id"] == project_id:
        if bill_rate is not None and float(bill_rate) != float(current["bill_rate"]):
            _ensure_can_manage(db, actor, project_repo.get_by_id(db, project_id))
            project_bill_code_repo.update_rate(
                db, project_id=project_id, bill_code_id=bill_code_id, bill_rate=bill_rate, role_id=current.get("role_id")
            )
        return
    if project_id:
        target = check_can_map(db, actor, project_id)
    if current:
        old = project_repo.get_by_id(db, current["project_id"])
        if old:
            _ensure_can_manage(db, actor, old)
        if assignment_repo.count_for_project_bill_code(db, current["project_id"], bill_code_id):
            raise ConflictError(
                f"This bill code is used by existing assignments on '{current['project_name']}', so it can't be moved or removed."
            )
        project_bill_code_repo.remove(db, project_id=current["project_id"], bill_code_id=bill_code_id)
    if not project_id:
        return
    rate = float(bill_rate if bill_rate is not None else 0)
    try:
        validate(db, [ProjectBillCodeIn(bill_code_id=bill_code_id, bill_rate=rate)], project_id, actor)
        project_bill_code_repo.add(db, project_id=project_id, bill_code_id=bill_code_id, bill_rate=rate)
    except Exception:
        if current:  # put it back where it was
            project_bill_code_repo.add(
                db, project_id=current["project_id"], bill_code_id=bill_code_id,
                bill_rate=float(current["bill_rate"]), role_id=current.get("role_id"),
            )
        raise
    if target.get("organization_id"):
        db.execute_write("UPDATE bill_codes SET organization_id = ? WHERE id = ? AND organization_id IS NULL",
                         (target["organization_id"], bill_code_id))

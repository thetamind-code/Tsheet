"""Read endpoint for the user-hierarchy tree (Organization -> Manager -> Project -> Employee), filterable by
organization, project manager or project. An admin sees everything; a manager sees only the people and projects
under their own hierarchy (themselves and everyone reporting to them, and those people's projects)."""
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.gateway.errors import ForbiddenError
from app.db.database import Database, get_db
from app.dependencies import is_admin, require_roles, require_feature
from app.models.hierarchy import HierarchyOut
from app.services import hierarchy_service, org_scope

router = APIRouter(prefix="/hierarchy", tags=["hierarchy"], dependencies=[Depends(require_feature("user_hierarchy"))])


@router.get("", response_model=HierarchyOut)
def get_hierarchy(
    project_id: Optional[str] = Query(default=None),
    manager_id: Optional[str] = Query(default=None),
    organization_id: Optional[str] = Query(default=None),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    scope = org_scope.scope_of(current_user)
    if scope is not None:  # an org admin is pinned to their own organization
        if organization_id and organization_id != scope:
            raise ForbiddenError("You can only access data of your own organization.")
        organization_id = scope
    return hierarchy_service.build(
        db, project_id=project_id, manager_id=manager_id, organization_id=organization_id,
        viewer_manager_id=None if is_admin(current_user) else current_user["id"],
    )

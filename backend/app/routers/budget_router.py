"""Project budgets and budget vs actual. Admins, and a project's own manager."""
from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.dependencies import require_roles, require_feature
from app.models.budget import BudgetIn, BudgetOut, BudgetSummaryRow
from app.services import budget_service

router = APIRouter(tags=["budgets"], dependencies=[Depends(require_feature("budget_vs_actual"))])


@router.get("/budgets/summary", response_model=list[BudgetSummaryRow])
def budget_summary(
    include_archived: bool = Query(default=False),
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Every project the caller can see (all for an admin, their own for a manager), worst health first."""
    return budget_service.summary(db, current_user, include_archived=include_archived)


@router.get("/projects/{project_id}/budget", response_model=BudgetOut)
def get_budget(
    project_id: str, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    return budget_service.get_project(db, current_user, project_id)


@router.put("/projects/{project_id}/budget", response_model=BudgetOut)
def save_budget(
    project_id: str,
    payload: BudgetIn,
    current_user: dict = Depends(require_roles("manager", "admin")),
    db: Database = Depends(get_db),
):
    """Set the hours and / or money budget. Clearing both removes the budget."""
    return budget_service.save_budget(db, current_user, project_id, payload)

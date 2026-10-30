"""Endpoints for approval delegation (a manager hands approvals to a person, by
email, or to the AI agent for a period). See app/services/delegation_service.py."""
from fastapi import APIRouter, Depends

from app.db.database import Database, get_db
from app.dependencies import require_roles, require_feature
from app.models.delegation import AiRunOut, DelegationCreate, DelegationOut
from app.services import delegation_service

router = APIRouter(prefix="/approval-delegations", tags=["approval-delegations"], dependencies=[Depends(require_feature("approval_delegation"))])


@router.get("", response_model=list[DelegationOut])
def my_delegations(current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    """Delegations the caller has given."""
    return delegation_service.list_given(db, current_user)


@router.get("/received", response_model=list[DelegationOut])
def received_delegations(current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    """Delegations other managers have given to the caller."""
    return delegation_service.list_received(db, current_user)


@router.post("", response_model=DelegationOut, status_code=201)
def create_delegation(
    payload: DelegationCreate, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    return delegation_service.create(db, current_user, payload)


@router.post("/ai/run", response_model=AiRunOut)
def run_ai_now(current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)):
    """Run the AI agent over the caller's submitted timesheets now (needs an AI delegation in force today)."""
    return delegation_service.sweep_for_manager(db, current_user["id"])


@router.delete("/{delegation_id}", status_code=204)
def revoke_delegation(
    delegation_id: str, current_user: dict = Depends(require_roles("manager", "admin")), db: Database = Depends(get_db)
):
    delegation_service.revoke(db, current_user, delegation_id)

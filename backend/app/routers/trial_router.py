"""Free trials. Public: the landing-page form. Superuser: review requests and the trial settings."""
from typing import Optional

from fastapi import APIRouter, Depends, Request

from app.db.database import Database, get_db
from app.dependencies import require_superuser
from app.gateway.errors import AppError
from app.models.trial import (
    TrialApprove,
    TrialApprovedOut,
    TrialConfigOut,
    TrialPlanOut,
    TrialPublicOut,
    TrialReject,
    TrialRequestCreate,
    TrialRequestOut,
    TrialSettings,
)
from app.services import trial_service

public_router = APIRouter(prefix="/public", tags=["trials-public"])
router = APIRouter(prefix="/trials", tags=["trials"])


def _client_ip(request: Request) -> Optional[str]:
    # Behind Caddy the last X-Forwarded-For entry is the address the proxy itself saw.
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[-1].strip()[:64] or None
    return request.client.host if request.client else None


@public_router.get("/trial-config", response_model=TrialConfigOut)
def trial_config(db: Database = Depends(get_db)):
    return trial_service.get_config(db)


@public_router.post("/trial-requests", response_model=TrialPublicOut, status_code=201)
def request_trial(payload: TrialRequestCreate, request: Request, db: Database = Depends(get_db)):
    ip = _client_ip(request)
    if trial_service.too_many_from(ip):
        raise AppError("Too many requests from this address — please try again in an hour.", code="RATE_LIMITED", status_code=429)
    return trial_service.submit_request(db, payload, ip)


@router.get("/settings", response_model=TrialSettings)
def get_settings(current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return trial_service.get_settings(db)


@router.put("/settings", response_model=TrialSettings)
def put_settings(payload: TrialSettings, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return trial_service.save_settings(db, payload)


@router.get("/plans", response_model=list[TrialPlanOut])
def plans(current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return trial_service.list_plans(db)


@router.get("/requests", response_model=list[TrialRequestOut])
def list_requests(status: Optional[str] = None, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return trial_service.list_requests(db, status)


@router.post("/requests/{request_id}/approve", response_model=TrialApprovedOut)
def approve(request_id: str, payload: TrialApprove, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return trial_service.approve(db, request_id, current_user, days=payload.days, seats=payload.seats, plan_key=payload.plan_key)


@router.post("/requests/{request_id}/reject", response_model=TrialRequestOut)
def reject(request_id: str, payload: TrialReject, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return trial_service.reject(db, request_id, current_user, reason=payload.reason)


@router.delete("/requests/{request_id}", status_code=204)
def delete_request(request_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    trial_service.delete_request(db, request_id)

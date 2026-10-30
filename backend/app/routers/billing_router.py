"""Billing endpoints (project billing model, billing runs, extra cost items, export).
See app/services/billing_service.py. Managers bill their own projects; admins any."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.db.database import Database, get_db
from app.dependencies import require_roles, require_feature
from app.models.billing import (
    BillingProjectOut, BillingSettingsIn, LineIn, RunCreate, RunDetail, RunSummary, RunUpdate,
)
from app.services import billing_service

router = APIRouter(prefix="/billing", tags=["billing"], dependencies=[Depends(require_feature("billing"))])
_who = require_roles("manager", "admin")


@router.get("/projects", response_model=list[BillingProjectOut])
def billing_projects(user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.list_projects(db, user)


@router.put("/projects/{project_id}", response_model=BillingProjectOut)
def save_billing_settings(project_id: str, payload: BillingSettingsIn, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.save_settings(db, user, project_id, payload)


@router.get("/runs", response_model=list[RunSummary])
def list_runs(project_id: Optional[str] = Query(default=None), user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.list_runs(db, user, project_id)


@router.post("/runs", response_model=RunDetail, status_code=201)
def create_run(payload: RunCreate, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.create_run(db, user, payload)


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: str, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.get_run(db, user, run_id)


@router.patch("/runs/{run_id}", response_model=RunDetail)
def update_run(run_id: str, payload: RunUpdate, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.update_run(db, user, run_id, payload)


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: str, user: dict = Depends(_who), db: Database = Depends(get_db)):
    billing_service.delete_run(db, user, run_id)


@router.post("/runs/{run_id}/recalculate", response_model=RunDetail)
def recalculate(run_id: str, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.regenerate_effort(db, user, run_id)


@router.post("/runs/{run_id}/status/{target}", response_model=RunDetail)
def set_status(run_id: str, target: str, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.set_status(db, user, run_id, target)


@router.post("/runs/{run_id}/lines", response_model=RunDetail, status_code=201)
def add_line(run_id: str, payload: LineIn, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.add_line(db, user, run_id, payload)


@router.put("/runs/{run_id}/lines/{line_id}", response_model=RunDetail)
def update_line(run_id: str, line_id: str, payload: LineIn, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.update_line(db, user, run_id, line_id, payload)


@router.delete("/runs/{run_id}/lines/{line_id}", response_model=RunDetail)
def delete_line(run_id: str, line_id: str, user: dict = Depends(_who), db: Database = Depends(get_db)):
    return billing_service.delete_line(db, user, run_id, line_id)


@router.get("/runs/{run_id}/export")
def export_run(run_id: str, format: str = Query(default="csv", pattern="^(csv|xlsx)$"),
               user: dict = Depends(_who), db: Database = Depends(get_db)):
    detail = billing_service.get_run(db, user, run_id)
    name = f"billing-{detail.project_name}-{detail.period_start}-{detail.period_end}".replace(" ", "_")
    if format == "xlsx":
        return Response(
            content=billing_service.export_xlsx(detail),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
        )
    return Response(
        content=billing_service.export_csv(detail), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )

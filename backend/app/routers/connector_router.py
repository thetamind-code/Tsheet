"""Admin-only endpoints for connectors (saved project-import sources). Mounted at /connectors."""
import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.db.database import Database, get_db
from app.dependencies import require_admin, require_feature
from app.gateway.errors import AppError
from app.models.connector import (
    ConnectorIn, ConnectorOut, ConnectorSchema, DetectIn, DetectOut, RunDetail, RunSummary,
)
from app.services import connector_service

router = APIRouter(prefix="/connectors", tags=["connectors"], dependencies=[Depends(require_feature("connectors"))])


# Fixed paths are declared before "/{connector_id}" so they aren't read as an id.
@router.get("/schema", response_model=ConnectorSchema)
def get_schema(current_user: dict = Depends(require_admin)):
    return connector_service.schema()


@router.post("/detect", response_model=DetectOut)
def detect(
    payload: str = Form(..., description="JSON: {connector_id?, source_type, config, mapping}"),
    file: Optional[UploadFile] = File(default=None),
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Reads a sample from the source and returns the fields it found, a suggested mapping and a preview."""
    try:
        body = DetectIn(**json.loads(payload))
    except Exception:
        raise AppError("Invalid request.", code="BAD_REQUEST")
    data = file.file.read() if file is not None else None
    return connector_service.detect(db, current_user, body, data, file.filename or "" if file is not None else "")


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return connector_service.get_run(db, run_id, current_user)


@router.get("", response_model=list[ConnectorOut])
def list_connectors(organization_id: Optional[str] = None, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """The superuser sees every organization's connectors (optionally one); an admin only their own organization's."""
    return connector_service.list_connectors(db, current_user, organization_id)


@router.post("", response_model=ConnectorOut, status_code=201)
def create_connector(payload: ConnectorIn, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return connector_service.create_connector(db, current_user, payload)


@router.get("/{connector_id}", response_model=ConnectorOut)
def get_connector(connector_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return connector_service.get_connector(db, connector_id, current_user)


@router.put("/{connector_id}", response_model=ConnectorOut)
def update_connector(connector_id: str, payload: ConnectorIn, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return connector_service.update_connector(db, current_user, connector_id, payload)


@router.delete("/{connector_id}", status_code=204)
def delete_connector(connector_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    connector_service.delete_connector(db, current_user, connector_id)


@router.post("/{connector_id}/run", response_model=RunDetail)
def run_connector(
    connector_id: str,
    file: Optional[UploadFile] = File(default=None),
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Runs the import now. A 'file' connector needs the file uploaded here; an 'http' connector fetches its URL."""
    data = file.file.read() if file is not None else None
    return connector_service.run(db, current_user, connector_id, data, (file.filename or "") if file is not None else "")


@router.get("/{connector_id}/runs", response_model=list[RunSummary])
def list_runs(connector_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return connector_service.list_runs(db, current_user, connector_id)

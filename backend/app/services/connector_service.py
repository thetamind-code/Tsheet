"""Connectors: saved project-import sources (a file, or a URL / REST API) with a field mapping.

A connector never writes anything itself. `run` loads the source, applies the mapping to get canonical
project records, and hands them to the same import engine as the Excel template
(project_import_service.import_records), so projects, bill codes, roles and organizations follow
exactly the same rules. Credentials are encrypted at rest and never sent back to the browser.
"""
import base64
import hashlib
import json
from typing import Any, Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.security import utcnow_iso
from app.db.database import Database
from app.gateway.errors import AppError, ConflictError, NotFoundError
from app.models.connector import (
    ConnectorIn, ConnectorOut, ConnectorSchema, DetectIn, DetectOut, FieldDef, RunDetail, RunSummary, ScheduleOut,
)
from app.models.project import ProjectImportOut
from app.repositories import connector_repo
from app.services import connector_schedule, connector_sources as src, org_scope
from app.services import project_import_service, task_import_service

MASK = "__secret__"
MAX_FILE_BYTES = 10 * 1024 * 1024
_SECRET_AUTH_KEYS = ("token", "value", "password")


# ------------------------------------------------------------- secrets ---

def _fernet() -> Fernet:
    secret = settings.CONNECTOR_SECRET_KEY or settings.JWT_SECRET_KEY
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _enc(v: Any) -> Any:
    if not v or not isinstance(v, str) or v == MASK or v.startswith("enc:"):
        return v
    return "enc:" + _fernet().encrypt(v.encode()).decode()


def _dec(v: Any) -> Any:
    if isinstance(v, str) and v.startswith("enc:"):
        try:
            return _fernet().decrypt(v[4:].encode()).decode()
        except InvalidToken:
            raise AppError("A stored credential can't be decrypted (the secret key changed). Re-enter it.", code="BAD_SECRET")
    return v


def _map_secrets(config: dict, fn) -> dict:
    out = json.loads(json.dumps(config or {}))
    auth = out.get("auth")
    if isinstance(auth, dict):
        for k in _SECRET_AUTH_KEYS:
            if auth.get(k):
                auth[k] = fn(auth[k])
    if isinstance(out.get("headers"), dict):
        out["headers"] = {k: (fn(v) if v else v) for k, v in out["headers"].items()}
    return out


def _mask(config: dict) -> dict:
    return _map_secrets(config, lambda v: MASK)


def _prepare_for_save(new: dict, old: Optional[dict]) -> dict:
    """Encrypts secrets; a masked value from the browser keeps what was stored before."""
    cfg = json.loads(json.dumps(new or {}))
    old = old or {}
    auth, old_auth = cfg.get("auth"), (old.get("auth") or {})
    if isinstance(auth, dict):
        for k in _SECRET_AUTH_KEYS:
            if auth.get(k) == MASK:
                auth[k] = old_auth.get(k, "")
    if isinstance(cfg.get("headers"), dict):
        old_h = old.get("headers") or {}
        for k, v in list(cfg["headers"].items()):
            if v == MASK:
                cfg["headers"][k] = old_h.get(k, "")
    return _map_secrets(cfg, _enc)


def _runtime_config(stored_or_new: dict, connector_id: Optional[str], db: Database) -> dict:
    """Config with secrets in the clear, for making the request (never stored or returned)."""
    cfg = json.loads(json.dumps(stored_or_new or {}))
    if connector_id:
        row = connector_repo.get(db, connector_id)
        old = json.loads(row["config"]) if row else {}
        auth, old_auth = cfg.get("auth"), (old.get("auth") or {})
        if isinstance(auth, dict):
            for k in _SECRET_AUTH_KEYS:
                if auth.get(k) == MASK:
                    auth[k] = old_auth.get(k, "")
        if isinstance(cfg.get("headers"), dict):
            for k, v in list(cfg["headers"].items()):
                if v == MASK:
                    cfg["headers"][k] = (old.get("headers") or {}).get(k, "")
    return _map_secrets(cfg, _dec)


# ----------------------------------------------------------------- crud ---

def _run_summary(r: dict) -> RunSummary:
    report = json.loads(r["report"]) if r.get("report") else {}
    return RunSummary(
        id=r["id"], connector_id=r["connector_id"], status=r["status"], started_at=str(r["started_at"]),
        finished_at=str(r["finished_at"]) if r.get("finished_at") else None, source_rows=r["source_rows"], created=r["created"],
        skipped=r["skipped"], failed=r["failed"], bill_codes_added=r["bill_codes_added"], bill_codes_created=r["bill_codes_created"],
        error=report.get("error"), triggered_by_name=r.get("triggered_by_name"), trigger=r.get("trigger_kind") or "manual",
    )


def _out(row: dict, last: Optional[dict] = None) -> ConnectorOut:
    return ConnectorOut(
        id=row["id"], organization_id=row.get("organization_id"), organization_name=row.get("organization_name"),
        name=row["name"], target=row.get("target") or "projects", source_type=row["source_type"], config=_mask(json.loads(row["config"] or "{}")),
        mapping=json.loads(row["mapping"] or "{}"), on_duplicate=row["on_duplicate"], created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]), last_run=_run_summary(last) if last else None,
        schedule=ScheduleOut(**connector_schedule.describe(row)),
    )


def schema() -> ConnectorSchema:
    return ConnectorSchema(
        project_fields=[FieldDef(key=k, label=l, required=r, hint=h) for k, l, r, h in src.PROJECT_FIELDS],
        bill_fields=[FieldDef(key=k, label=l, required=r, hint=h) for k, l, r, h in src.BILL_FIELDS],
        task_fields=[FieldDef(key=k, label=l, required=r, hint=h) for k, l, r, h in src.TASK_FIELDS],
    )


def _row_for(db: Database, user: dict, connector_id: str) -> dict:
    """The connector, if it exists and the user may use it (an organization's admin: only their own organization's)."""
    row = connector_repo.get(db, connector_id)
    if not row:
        raise NotFoundError("Connector not found.")
    org_scope.ensure_org(user, row.get("organization_id"))
    return row


def _org_for_save(db: Database, user: dict, requested: Optional[str]) -> str:
    """Which organization a connector belongs to: the superuser picks one, an admin's is always their own."""
    scope = org_scope.scope_of(user)
    if scope is None:
        if not requested:
            raise AppError("Choose the organization this connector is for.", code="ORGANIZATION_REQUIRED", status_code=400)
        if not db.fetch_one("SELECT id FROM organizations WHERE id = ?", (requested,)):
            raise NotFoundError("Organization not found.")
        return requested
    if scope == org_scope.NO_ORG:
        raise AppError("Your account isn't tied to an organization yet.", code="ORGANIZATION_REQUIRED", status_code=400)
    if requested and requested != scope:
        raise AppError("You can only set up connectors for your own organization.", code="FORBIDDEN", status_code=403)
    return scope


def list_connectors(db: Database, user: dict, organization_id: Optional[str] = None) -> list[ConnectorOut]:
    scope = org_scope.scope_of(user)
    if scope is not None:
        organization_id = scope
    last = connector_repo.last_runs(db)
    return [_out(r, last.get(r["id"])) for r in connector_repo.list_all(db, organization_id)]


def get_connector(db: Database, connector_id: str, user: Optional[dict] = None) -> ConnectorOut:
    row = _row_for(db, user, connector_id) if user else connector_repo.get(db, connector_id)
    if not row:
        raise NotFoundError("Connector not found.")
    return _out(row, connector_repo.last_runs(db).get(connector_id))


def _validate(payload: ConnectorIn) -> None:
    if payload.source_type == "http":
        url = (payload.config.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ConflictError("Enter a URL that starts with http:// or https://.")
        if (payload.config.get("format") or "json") not in ("json", "csv", "xlsx"):
            raise ConflictError("Format must be json, csv or xlsx.")
    if payload.mapping and not (payload.mapping.get("fields") or {}).get("name"):
        raise ConflictError("Map the 'Task name' field." if payload.target == "tasks" else "Map the 'Project name' field.")
    if payload.target == "tasks" and payload.mapping:
        has_project = (payload.mapping.get("fields") or {}).get("project") or (payload.mapping.get("defaults") or {}).get("project")
        if not has_project:
            raise ConflictError("Map the 'Project' field, or set a default project.")
        if payload.mapping.get("on_existing") not in (None, "skip", "update", "fail"):
            raise ConflictError("On re-import must be skip, update or fail.")


def _schedule_for_save(payload: ConnectorIn) -> dict:
    sch = payload.schedule.model_dump()
    if sch["frequency"] != "none":
        if payload.source_type != "http":
            raise ConflictError("Only a URL / API connector can run on a schedule; a file has to be uploaded each time.")
        hh, mm = int(sch["time"][:2]), int(sch["time"][3:5])
        if hh > 23 or mm > 59:
            raise ConflictError("Enter the time as HH:MM (24-hour).")
        if not (payload.mapping.get("fields") or {}).get("name"):
            raise ConflictError("Map the fields before scheduling, so each run knows what to import.")
    return connector_schedule.schedule_values(sch)


def create_connector(db: Database, user: dict, payload: ConnectorIn) -> ConnectorOut:
    _validate(payload)
    schedule = _schedule_for_save(payload)
    org_id = _org_for_save(db, user, payload.organization_id)
    if connector_repo.get_by_name_ci(db, payload.name.strip(), org_id):
        raise ConflictError("A connector with this name already exists in this organization.")
    cid = connector_repo.create(
        db, organization_id=org_id, name=payload.name.strip(), target=payload.target, source_type=payload.source_type, config=_prepare_for_save(payload.config, None),
        mapping=payload.mapping, on_duplicate=payload.on_duplicate, created_by=user["id"], schedule=schedule,
    )
    db.commit()
    return get_connector(db, cid)


def update_connector(db: Database, user: dict, connector_id: str, payload: ConnectorIn) -> ConnectorOut:
    row = _row_for(db, user, connector_id)
    _validate(payload)
    schedule = _schedule_for_save(payload)
    org_id = _org_for_save(db, user, payload.organization_id or row.get("organization_id"))
    clash = connector_repo.get_by_name_ci(db, payload.name.strip(), org_id)
    if clash and clash["id"] != connector_id:
        raise ConflictError("A connector with this name already exists in this organization.")
    connector_repo.update(
        db, connector_id, organization_id=org_id, name=payload.name.strip(), target=payload.target, source_type=payload.source_type,
        config=_prepare_for_save(payload.config, json.loads(row["config"] or "{}")), mapping=payload.mapping, on_duplicate=payload.on_duplicate,
        schedule=schedule,
    )
    db.commit()
    return get_connector(db, connector_id)


def delete_connector(db: Database, user: dict, connector_id: str) -> None:
    _row_for(db, user, connector_id)
    connector_repo.delete(db, connector_id)
    db.commit()


# ------------------------------------------------------- load / detect ---

def _load(source_type: str, config: dict, file_bytes: Optional[bytes], filename: str) -> src.SourceData:
    if source_type == "file":
        if not file_bytes:
            raise AppError("Choose a file to import.", code="NO_FILE")
        if len(file_bytes) > MAX_FILE_BYTES:
            raise AppError("That file is too large (10 MB max).", code="FILE_TOO_LARGE", status_code=413)
        return src.parse_bytes(file_bytes, config.get("format") or "auto", config, filename)
    return src.load_http(config)


def detect(db: Database, user: dict, payload: DetectIn, file_bytes: Optional[bytes], filename: str) -> DetectOut:
    if payload.connector_id:
        _row_for(db, user, payload.connector_id)  # reusing a saved connector's secrets needs access to it
    cfg = _runtime_config(payload.config, payload.connector_id, db)
    source = _load(payload.source_type, cfg, file_bytes, filename)
    info = src.detect(source, cfg, payload.target)
    mapped: list[dict] = []
    if payload.mapping and (payload.mapping.get("fields") or {}).get("name"):
        try:
            build = src.build_task_records if payload.target == "tasks" else src.build_records
            recs, _ = build(source, payload.mapping)
            mapped = recs[:5]
        except AppError:
            mapped = []
    return DetectOut(**info, mapped_preview=json.loads(json.dumps(mapped, default=str)))


# ------------------------------------------------------------------ run ---

def run(db: Database, user: dict, connector_id: str, file_bytes: Optional[bytes], filename: str, trigger: str = "manual") -> RunDetail:
    row = _row_for(db, user, connector_id)
    config = json.loads(row["config"] or "{}")
    mapping = json.loads(row["mapping"] or "{}")
    started = utcnow_iso()
    report: Optional[ProjectImportOut] = None
    error: Optional[str] = None
    source_rows = 0
    target = row.get("target") or "projects"
    try:
        if not (mapping.get("fields") or {}).get("name"):
            raise AppError("This connector has no field mapping yet. Edit it and map the fields.", code="BAD_MAPPING")
        source = _load(row["source_type"], _map_secrets(config, _dec), file_bytes, filename)
        if target == "tasks":
            records, notes = src.build_task_records(source, mapping)
            source_rows = len(records)
            report = task_import_service.import_records(
                db, records, current_user=user, on_existing=mapping.get("on_existing") or row["on_duplicate"], notes=notes,
                organization_id=row.get("organization_id"),
            )
        else:
            records, notes = src.build_records(source, mapping)
            source_rows = len(records)
            report = project_import_service.import_records(
                db, records, current_user=user, on_duplicate=row["on_duplicate"], notes=notes, organization_id=row.get("organization_id")
            )
    except AppError as e:
        db.rollback()
        error = e.message
    if report is not None:
        status = "success" if report.failed == 0 else ("partial" if report.created + report.updated > 0 else "failed")
        counts = dict(created=report.created + report.updated, skipped=report.skipped, failed=report.failed,
                      bill_codes_added=report.bill_codes_added, bill_codes_created=report.bill_codes_created)
        body = report.model_dump()
    else:
        status, counts, body = "failed", dict(created=0, skipped=0, failed=0, bill_codes_added=0, bill_codes_created=0), {"error": error}
    rid = connector_repo.add_run(db, connector_id=connector_id, status=status, started_at=started, source_rows=source_rows,
                                 report=body, triggered_by=user["id"], trigger_kind=trigger, **counts)
    db.commit()
    return get_run(db, rid)


def list_runs(db: Database, user: dict, connector_id: str) -> list[RunSummary]:
    _row_for(db, user, connector_id)
    return [_run_summary(r) for r in connector_repo.list_runs(db, connector_id)]


def get_run(db: Database, run_id: str, user: Optional[dict] = None) -> RunDetail:
    r = connector_repo.get_run(db, run_id)
    if not r:
        raise NotFoundError("Run not found.")
    if user:
        _row_for(db, user, r["connector_id"])
    body = json.loads(r["report"]) if r.get("report") else {}
    report = ProjectImportOut(**body) if body and "results" in body else None
    return RunDetail(**_run_summary(r).model_dump(), report=report)

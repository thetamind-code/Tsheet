"""Documents menu logic: who may see / manage which organization's documents, uploads, listing, delete, re-index."""
import hashlib
import logging
import re
from pathlib import Path
from typing import Optional

from app.core.config import settings
from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database
from app.gateway.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.repositories import rag_document_repo as repo
from app.services import org_scope
from app.services.rag import embeddings, ingestion, parsers, store

log = logging.getLogger("tsheet.rag")

# Who may search / ask about a document. Each level includes the roles above it.
LEVELS = ("managers", "admins", "superuser")


def readable_levels(user: dict) -> list[str]:
    """The access levels this person's chat and search may draw on."""
    if user["role"] == "admin" and user.get("is_superuser"):
        return list(LEVELS)
    if user["role"] == "admin":
        return ["managers", "admins"]
    return ["managers"]


def check_level(level: Optional[str], user: dict) -> str:
    level = (level or "managers").strip().lower()
    if level not in LEVELS:
        raise AppError("Choose who can see the document: managers, admins or superuser.", code="VALIDATION_ERROR", status_code=422)
    if level not in readable_levels(user):  # an admin can't hand out a level they themselves can't see
        raise ForbiddenError("Only the superuser can make a document superuser-only.")
    return level


class RagUnavailable(AppError):
    def __init__(self, message: str):
        super().__init__(message, code="RAG_UNAVAILABLE", status_code=503)


def current_key() -> Optional[str]:
    try:
        embeddings.check_configured()
        return embeddings.embed_key()
    except Exception:
        return None


def status(db: Database, user: dict) -> dict:
    """What the chat widget and Documents page need to know before doing anything."""
    info = {"enabled": settings.RAG_ENABLED, "configured": False, "message": "", "answering": False, "documents": 0, "needs_reindex": 0}
    if not settings.RAG_ENABLED:
        info["message"] = "Document search is switched off."
        return info
    try:
        embeddings.check_configured()
    except embeddings.RagNotConfigured as exc:
        info["message"] = str(exc)
        return info
    ok, msg = store.healthy()
    info["configured"] = ok
    info["message"] = msg
    from app.services.rag import llm
    info["answering"] = llm.available()
    try:
        info["documents"], info["needs_reindex"] = repo.count_ready(db, read_orgs(db, user, None), current_key(), readable_levels(user))
    except ForbiddenError:
        info["documents"] = 0
    return info


def guard() -> None:
    try:
        embeddings.check_configured()
    except embeddings.RagNotConfigured as exc:
        raise RagUnavailable(str(exc))
    ok, msg = store.healthy()
    if not ok:
        raise RagUnavailable(msg)


# ------------------------------- organization scoping -------------------------------

def read_orgs(db: Database, user: dict, requested: Optional[str]) -> Optional[list[str]]:
    """Organizations whose documents this person may search / read. None = all (superuser with no pick)."""
    if user["role"] == "admin" and user.get("is_superuser"):
        return [requested] if requested else None
    if user["role"] == "admin":
        org_scope.ensure_org(user, requested or org_scope.scope_of(user))
        scope = org_scope.scope_of(user)
        if scope == org_scope.NO_ORG:
            raise ForbiddenError("You aren't tied to an organization yet; ask the superuser to assign you one.")
        return [scope]
    if user["role"] == "manager":
        home = org_scope.home_org(db, user)
        if not home:
            raise ForbiddenError("You aren't part of an organization yet, so there are no documents to search.")
        if requested and requested != home:
            raise ForbiddenError("You can only search your own organization's documents.")
        return [home]
    raise ForbiddenError("You don't have permission to perform this action.")


def write_org(db: Database, user: dict, requested: Optional[str]) -> str:
    """The single organization an upload belongs to (admin: their own; superuser: must choose)."""
    orgs = read_orgs(db, user, requested)
    if not orgs or len(orgs) != 1:
        raise AppError("Choose which organization these documents belong to.", code="VALIDATION_ERROR", status_code=422)
    if not db.fetch_one("SELECT id FROM organizations WHERE id = ?", (orgs[0],)):
        raise NotFoundError("Organization not found.")
    return orgs[0]


def _doc_for_admin(db: Database, user: dict, doc_id: str) -> dict:
    doc = repo.get(db, doc_id)
    # a document above the caller's level doesn't exist as far as they can tell (superuser-only ones are hidden from admins)
    if not doc or doc["access_level"] not in readable_levels(user):
        raise NotFoundError("Document not found.")
    org_scope.ensure_org(user, doc["organization_id"])
    return doc


# ------------------------------------ operations ------------------------------------

def _safe_name(name: str) -> str:
    name = re.sub(r"[\x00-\x1f\\/]+", "_", (name or "").split("/")[-1].split("\\")[-1]).strip().strip(".")
    return (name or "document")[:200]


def _out(d: dict, key: Optional[str]) -> dict:
    return {
        "id": d["id"], "organization_id": d["organization_id"], "organization_name": d["organization_name"],
        "filename": d["filename"], "file_type": d["file_type"], "size_bytes": d["size_bytes"], "status": d["status"],
        "access_level": d["access_level"],
        "error": d["error"], "chunk_count": d["chunk_count"], "page_count": d["page_count"],
        "stale": bool(d["status"] == "ready" and key and d["embed_key"] != key),
        "uploaded_by": d["uploaded_by_email"], "created_at": str(d["created_at"]), "updated_at": str(d["updated_at"]),
    }


def list_documents(db: Database, user: dict, organization_id: Optional[str]) -> list[dict]:
    key = current_key()
    return [_out(d, key) for d in repo.list_for(db, read_orgs(db, user, organization_id), readable_levels(user))]


def upload(db: Database, user: dict, filename: str, data: bytes, organization_id: Optional[str], access_level: Optional[str] = None) -> dict:
    guard()
    level = check_level(access_level, user)
    org_id = write_org(db, user, organization_id)
    name = _safe_name(filename)
    if len(data) > settings.RAG_MAX_UPLOAD_MB * 1024 * 1024:
        raise AppError(f"Files can be up to {settings.RAG_MAX_UPLOAD_MB} MB.", code="VALIDATION_ERROR", status_code=413)
    try:
        kind = parsers.file_type(name)
        parsers.verify_signature(kind, data)
    except parsers.ParseError as exc:
        raise AppError(str(exc), code="VALIDATION_ERROR", status_code=422)
    sha = hashlib.sha256(data).hexdigest()
    dup = repo.find_by_sha(db, org_id, sha)
    if dup:
        if dup["access_level"] not in readable_levels(user):  # don't reveal the name of a document they can't see
            raise ConflictError("This file is already uploaded.")
        raise ConflictError(f"This file is already uploaded as “{dup['filename']}”.")
    doc_id = new_uuid()
    folder = Path(settings.UPLOAD_DIR) / "rag" / org_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{doc_id}.{kind}"
    path.write_bytes(data)
    try:
        repo.insert(db, {"id": doc_id, "organization_id": org_id, "filename": name, "file_type": kind, "size_bytes": len(data),
                         "sha256": sha, "storage_path": str(path), "access_level": level, "uploaded_by": user["id"], "now": utcnow_iso()})
        db.commit()  # the worker reads the row from its own connection
    except Exception:
        path.unlink(missing_ok=True)
        raise
    ingestion.submit(doc_id)
    return _out(repo.get(db, doc_id), current_key())


def set_access(db: Database, user: dict, doc_id: str, level: Optional[str]) -> dict:
    """Takes effect immediately: visibility is checked when someone searches, so nothing needs re-indexing."""
    doc = _doc_for_admin(db, user, doc_id)
    level = check_level(level, user)
    repo.set_access(db, doc_id, level, utcnow_iso())
    return _out(repo.get(db, doc_id), current_key())


def get_file(db: Database, user: dict, doc_id: str) -> tuple[Path, str]:
    doc = _doc_for_admin(db, user, doc_id)
    path = Path(doc["storage_path"])
    if not path.exists():
        raise NotFoundError("The original file is no longer on the server.")
    return path, doc["filename"]


def delete(db: Database, user: dict, doc_id: str) -> None:
    doc = _doc_for_admin(db, user, doc_id)
    try:
        embeddings.check_configured()
        store.delete_document(doc_id, doc["embed_key"] or None)
        if doc["embed_key"] and doc["embed_key"] != current_key():
            store.delete_document(doc_id)
    except (embeddings.RagNotConfigured, store.StoreError) as exc:
        log.warning("Deleting vectors of %s failed: %s", doc_id, exc)
    repo.delete(db, doc_id)
    db.commit()
    Path(doc["storage_path"]).unlink(missing_ok=True)


def reindex(db: Database, user: dict, doc_id: str) -> dict:
    guard()
    doc = _doc_for_admin(db, user, doc_id)
    if doc["status"] == "processing":
        raise ConflictError("This document is being processed right now.")
    if not Path(doc["storage_path"]).exists():
        raise NotFoundError("The original file is no longer on the server; upload it again.")
    old_key = doc["embed_key"]
    repo.requeue(db, doc_id, utcnow_iso())
    db.commit()
    if old_key and old_key != current_key():
        try:
            store.delete_document(doc_id, old_key)  # drop vectors of the previous model
        except store.StoreError:
            pass
    ingestion.submit(doc_id)
    return _out(repo.get(db, doc_id), current_key())


def reindex_stale(db: Database, user: dict, organization_id: Optional[str]) -> int:
    guard()
    key = current_key()
    n = 0
    for d in repo.list_for(db, read_orgs(db, user, organization_id), readable_levels(user)):
        if d["status"] == "failed" or (d["status"] == "ready" and d["embed_key"] != key):
            reindex(db, user, d["id"])
            n += 1
    return n

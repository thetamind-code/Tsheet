"""Documents: admins upload and manage the knowledge base; managers and admins search it and ask questions.

  GET    /documents/status        readiness (any manager / admin)
  POST   /documents/search        semantic passage search (manager / admin)
  POST   /documents/ask           answer with citations (manager / admin)
  GET    /documents               list            (admin; superuser may pass organization_id)
  POST   /documents               upload one file (admin) -> 202, processed in the background; access_level = managers | admins | superuser
  PATCH  /documents/{id}          change who can see it (admin)
  GET    /documents/{id}/file     download the original (admin)
  POST   /documents/{id}/reindex  re-process a document (admin)
  POST   /documents/reindex       re-process failed / out-of-date documents (admin)
  DELETE /documents/{id}          remove file and vectors (admin)
"""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi import Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.db.database import Database, get_db
from app.dependencies import require_admin, require_roles
from app.gateway.errors import AppError
from app.services.rag import document_service as svc
from app.services.rag import embeddings, retrieval, store

router = APIRouter(prefix="/documents", tags=["documents"])
reader = require_roles("manager", "admin")


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=8, ge=1, le=20)
    organization_id: Optional[str] = None
    document_ids: Optional[list[str]] = Field(default=None, max_length=50)


class AccessIn(BaseModel):
    access_level: str = Field(min_length=1, max_length=20)


class Turn(BaseModel):
    role: str
    content: str = Field(max_length=4000)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=20)
    organization_id: Optional[str] = None
    document_ids: Optional[list[str]] = Field(default=None, max_length=50)


@router.get("/status")
def get_status(user: dict = Depends(reader), db: Database = Depends(get_db)):
    return svc.status(db, user)


@router.post("/search")
def search(body: SearchIn, user: dict = Depends(reader), db: Database = Depends(get_db)):
    orgs = svc.read_orgs(db, user, body.organization_id)
    svc.guard()
    try:
        return {"query": body.query, "results": retrieval.search(db, body.query, orgs, svc.readable_levels(user), top_k=body.top_k, document_ids=body.document_ids)}
    except (embeddings.EmbeddingError, store.StoreError) as exc:
        raise svc.RagUnavailable(str(exc))


@router.post("/ask")
def ask(body: AskIn, user: dict = Depends(reader), db: Database = Depends(get_db)):
    orgs = svc.read_orgs(db, user, body.organization_id)
    svc.guard()
    try:
        return retrieval.ask(db, body.question, [t.model_dump() for t in body.history], orgs, svc.readable_levels(user),
                             document_ids=body.document_ids)
    except (embeddings.EmbeddingError, store.StoreError) as exc:
        raise svc.RagUnavailable(str(exc))


@router.get("")
def list_documents(organization_id: Optional[str] = Query(default=None), user: dict = Depends(require_admin),
                   db: Database = Depends(get_db)):
    return svc.list_documents(db, user, organization_id)


@router.post("", status_code=202)
async def upload(file: UploadFile = File(...), organization_id: Optional[str] = Form(default=None), access_level: Optional[str] = Form(default=None),
                 user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    limit = settings.RAG_MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)  # never buffer more than one byte past the limit
    return svc.upload(db, user, file.filename or "document", data, organization_id, access_level)


@router.post("/reindex")
def reindex_all(organization_id: Optional[str] = Query(default=None), user: dict = Depends(require_admin),
                db: Database = Depends(get_db)):
    return {"queued": svc.reindex_stale(db, user, organization_id)}


@router.get("/{doc_id}/file")
def download(doc_id: str, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    path, name = svc.get_file(db, user, doc_id)
    return FileResponse(path, filename=name)


@router.patch("/{doc_id}")
def set_access(doc_id: str, body: AccessIn, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return svc.set_access(db, user, doc_id, body.access_level)


@router.post("/{doc_id}/reindex")
def reindex(doc_id: str, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return svc.reindex(db, user, doc_id)


@router.delete("/{doc_id}", status_code=204)
def delete(doc_id: str, user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    svc.delete(db, user, doc_id)
    return Response(status_code=204)

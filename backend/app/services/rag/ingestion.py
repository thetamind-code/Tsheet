"""Background ingestion: file -> text -> chunks -> embeddings -> Milvus. Runs in a small thread pool inside the API
process. A document moves queued -> processing -> ready | failed; the admin sees the state (and the reason when it failed).

Safe to repeat: a re-run first removes the document's old vectors. A worker that dies mid-way leaves the row in
'processing'; resume_pending() (called at startup) re-queues rows that have been stuck longer than
RAG_STALE_PROCESSING_MINUTES."""
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.core.config import settings
from app.core.security import format_datetime, utcnow_iso
from app.db.database import get_connection
from app.repositories import rag_document_repo as repo
from app.services.rag import chunker, embeddings, parsers, store

log = logging.getLogger("tsheet.rag")
_pool: ThreadPoolExecutor | None = None


def _executor() -> ThreadPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=max(settings.RAG_INGEST_WORKERS, 1), thread_name_prefix="rag-ingest")
    return _pool


def submit(doc_id: str) -> None:
    _executor().submit(process, doc_id)


def process(doc_id: str) -> None:
    with get_connection() as db:
        doc = repo.get(db, doc_id)
        if not doc or not repo.claim(db, doc_id, utcnow_iso()):
            return
        db.commit()
    try:
        embeddings.check_configured()
        data = Path(doc["storage_path"]).read_bytes()
        segments, pages = parsers.parse(doc["file_type"], data)
        chunks = chunker.chunk(segments)
        if not chunks:
            raise parsers.ParseError("No text could be extracted.")
        key = embeddings.embed_key()
        title = doc["filename"]
        vectors = embeddings.embed([f"{title} | {c.locator}\n{c.text}" if c.locator else f"{title}\n{c.text}" for c in chunks])
        store.delete_document(doc_id, key)  # idempotent re-runs
        store.add_chunks(doc["organization_id"], doc_id, title,
                         [{"index": c.index, "text": c.text, "locator": c.locator} for c in chunks], vectors)
        with get_connection() as db:
            if repo.get(db, doc_id):  # may have been deleted while processing
                repo.mark_ready(db, doc_id, chunks=len(chunks), pages=pages, embed_key=key, now=utcnow_iso())
            else:
                store.delete_document(doc_id, key)
    except (parsers.ParseError, embeddings.RagNotConfigured, embeddings.EmbeddingError, store.StoreError) as exc:
        log.warning("Ingestion of %s failed: %s", doc_id, exc)
        _fail(doc_id, str(exc))
    except Exception as exc:
        log.exception("Ingestion of %s crashed", doc_id)
        _fail(doc_id, f"Unexpected error ({type(exc).__name__}). See the server log.")


def _fail(doc_id: str, message: str) -> None:
    try:
        with get_connection() as db:
            repo.mark_failed(db, doc_id, message, utcnow_iso())
    except Exception:
        log.exception("Couldn't record the failure of %s", doc_id)


def resume_pending() -> int:
    """Queue whatever was waiting (or stuck mid-way) when the server last stopped."""
    cutoff = format_datetime(datetime.now(timezone.utc) - timedelta(minutes=settings.RAG_STALE_PROCESSING_MINUTES))
    ids: list[str] = []
    try:
        with get_connection() as db:
            for row in repo.pending(db, cutoff):
                if row["status"] == "processing":
                    repo.requeue(db, row["id"], utcnow_iso())
                ids.append(row["id"])
        for doc_id in ids:  # after the commit above, so the workers see the 'queued' rows
            submit(doc_id)
    except Exception:
        log.exception("Couldn't resume pending document ingestion")
    n = len(ids)
    return n

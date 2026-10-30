"""SQL for the rag_documents table (uploaded files; their chunks and vectors live in Milvus)."""
from typing import Optional

from app.db.database import Database

_COLS = ("d.id, d.organization_id, o.name AS organization_name, d.filename, d.file_type, d.size_bytes, d.sha256, "
         "d.storage_path, d.status, d.access_level, d.error, d.chunk_count, d.page_count, d.embed_key, d.uploaded_by, "
         "u.email AS uploaded_by_email, d.created_at, d.updated_at")
_FROM = ("FROM rag_documents d JOIN organizations o ON o.id = d.organization_id "
         "LEFT JOIN users u ON u.id = d.uploaded_by")


def insert(db: Database, row: dict) -> None:
    db.execute_write(
        "INSERT INTO rag_documents (id, organization_id, filename, file_type, size_bytes, sha256, storage_path, status, "
        "access_level, uploaded_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)",
        (row["id"], row["organization_id"], row["filename"], row["file_type"], row["size_bytes"], row["sha256"],
         row["storage_path"], row["access_level"], row["uploaded_by"], row["now"], row["now"]))


def get(db: Database, doc_id: str) -> Optional[dict]:
    return db.fetch_one(f"SELECT {_COLS} {_FROM} WHERE d.id = ?", (doc_id,))


def find_by_sha(db: Database, org_id: str, sha: str) -> Optional[dict]:
    return db.fetch_one(f"SELECT {_COLS} {_FROM} WHERE d.organization_id = ? AND d.sha256 = ?", (org_id, sha))


def list_for(db: Database, org_ids: Optional[list[str]], levels: list[str]) -> list[dict]:
    """Documents in these organizations whose access level is one the caller may read."""
    where, params = "d.access_level IN (" + ", ".join("?" for _ in levels) + ")", list(levels)
    if org_ids is not None:
        if not org_ids:
            return []
        where += " AND d.organization_id IN (" + ", ".join("?" for _ in org_ids) + ")"
        params += list(org_ids)
    return db.fetch_all(f"SELECT {_COLS} {_FROM} WHERE {where} ORDER BY d.created_at DESC", tuple(params))


def ready_ids(db: Database, doc_ids: list[str]) -> dict[str, dict]:
    """doc id -> {filename, organization_id, access_level} for the documents that are ready (deleted / failed ones drop out)."""
    if not doc_ids:
        return {}
    marks = ", ".join("?" for _ in doc_ids)
    rows = db.fetch_all(f"SELECT id, filename, organization_id, access_level FROM rag_documents WHERE status = 'ready' AND id IN ({marks})", tuple(doc_ids))
    return {r["id"]: r for r in rows}


def count_ready(db: Database, org_ids: Optional[list[str]], embed_key: Optional[str], levels: list[str]) -> tuple[int, int]:
    """(searchable, out_of_date) among the ready documents the caller may see (`levels` = access levels they can read):
    indexed with the current embedding key / indexed with another."""
    where, params = "status = 'ready' AND access_level IN (" + ", ".join("?" for _ in levels) + ")", list(levels)
    if org_ids is not None:
        if not org_ids:
            return 0, 0
        where += " AND organization_id IN (" + ", ".join("?" for _ in org_ids) + ")"
        params += list(org_ids)
    rows = db.fetch_all(f"SELECT embed_key, COUNT(*) AS n FROM rag_documents WHERE {where} GROUP BY embed_key", tuple(params))
    ok = sum(int(r["n"]) for r in rows if embed_key is None or r["embed_key"] == embed_key)
    stale = sum(int(r["n"]) for r in rows) - ok
    return ok, stale


def hidden_ids(db: Database, org_ids: Optional[list[str]], levels: list[str], limit: int = 1000) -> list[str]:
    """Ids of documents in these organizations that the caller may NOT read (their access level isn't in `levels`)."""
    where, params = "access_level NOT IN (" + ", ".join("?" for _ in levels) + ")", list(levels)
    if org_ids is not None:
        if not org_ids:
            return []
        where += " AND organization_id IN (" + ", ".join("?" for _ in org_ids) + ")"
        params += list(org_ids)
    rows = db.fetch_all(f"SELECT id FROM rag_documents WHERE {where} LIMIT {int(limit)}", tuple(params))
    return [r["id"] for r in rows]


def set_access(db: Database, doc_id: str, level: str, now: str) -> None:
    db.execute_write("UPDATE rag_documents SET access_level = ?, updated_at = ? WHERE id = ?", (level, now, doc_id))


def claim(db: Database, doc_id: str, now: str) -> bool:
    """queued -> processing; False when someone else already took it."""
    return db.execute_write("UPDATE rag_documents SET status = 'processing', error = NULL, updated_at = ? WHERE id = ? AND status = 'queued'",
                            (now, doc_id)) == 1


def mark_ready(db: Database, doc_id: str, *, chunks: int, pages: int, embed_key: str, now: str) -> None:
    db.execute_write("UPDATE rag_documents SET status = 'ready', error = NULL, chunk_count = ?, page_count = ?, embed_key = ?, updated_at = ? WHERE id = ?",
                     (chunks, pages, embed_key, now, doc_id))


def mark_failed(db: Database, doc_id: str, error: str, now: str) -> None:
    db.execute_write("UPDATE rag_documents SET status = 'failed', error = ?, chunk_count = 0, updated_at = ? WHERE id = ?",
                     (error[:580], now, doc_id))


def requeue(db: Database, doc_id: str, now: str) -> None:
    db.execute_write("UPDATE rag_documents SET status = 'queued', error = NULL, updated_at = ? WHERE id = ?", (now, doc_id))


def pending(db: Database, stale_before: str) -> list[dict]:
    """Queued documents, plus ones stuck in 'processing' since before `stale_before` (the worker died mid-way)."""
    return db.fetch_all("SELECT id, status, updated_at FROM rag_documents WHERE status = 'queued' OR (status = 'processing' AND updated_at < ?)",
                        (stale_before,))


def delete(db: Database, doc_id: str) -> None:
    db.execute_write("DELETE FROM rag_documents WHERE id = ?", (doc_id,))

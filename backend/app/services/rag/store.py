"""Milvus access. One collection per embedding key (provider + model + dimension), so vectors from different models are
never compared. Every chunk row carries its organization id and every search filters on it: tenants never see each
other's text. COSINE similarity on normalised vectors.

RAG_MILVUS_URI is a file path (Milvus Lite, embedded: one backend process only, Linux/macOS) or a server URL."""
import logging
import re
import threading
from typing import Optional

from app.core.config import settings
from app.services.rag import embeddings
from app.services.rag.embeddings import RagNotConfigured

log = logging.getLogger("tsheet.rag")

_client = None
_lock = threading.Lock()
_ready: set[str] = set()
_FIELDS = ["doc_id", "org_id", "title", "locator", "chunk_index", "text"]


class StoreError(Exception):
    """Milvus couldn't be used."""


def _get_client():
    global _client
    with _lock:
        if _client is None:
            try:
                from pymilvus import MilvusClient
            except ImportError as exc:
                raise RagNotConfigured("pymilvus isn't installed. Run: pip install -r requirements.txt") from exc
            uri = settings.RAG_MILVUS_URI.strip()
            if not uri:
                raise RagNotConfigured("RAG_MILVUS_URI isn't set.")
            kwargs = {"uri": uri}
            if settings.RAG_MILVUS_TOKEN:
                kwargs["token"] = settings.RAG_MILVUS_TOKEN
            if "://" not in uri:  # embedded file
                from pathlib import Path

                Path(uri).parent.mkdir(parents=True, exist_ok=True)
            try:
                _client = MilvusClient(**kwargs)
            except Exception as exc:
                raise StoreError(f"Couldn't connect to Milvus at {uri}: {exc}") from exc
        return _client


def collection_name(key: Optional[str] = None) -> str:
    key = key or embeddings.embed_key()
    return re.sub(r"[^a-zA-Z0-9_]", "_", f"{settings.RAG_MILVUS_COLLECTION}_{key}")[:250]


def ensure_collection() -> str:
    name = collection_name()
    if name in _ready:
        return name
    from pymilvus import DataType

    c = _get_client()
    try:
        if not c.has_collection(name):
            schema = c.create_schema(auto_id=False, enable_dynamic_field=False)
            schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=80)
            schema.add_field("org_id", DataType.VARCHAR, max_length=64)
            schema.add_field("doc_id", DataType.VARCHAR, max_length=64)
            schema.add_field("chunk_index", DataType.INT64)
            schema.add_field("title", DataType.VARCHAR, max_length=512)
            schema.add_field("locator", DataType.VARCHAR, max_length=256)
            schema.add_field("text", DataType.VARCHAR, max_length=8192)
            schema.add_field("vector", DataType.FLOAT_VECTOR, dim=embeddings.dimension())
            idx = c.prepare_index_params()
            idx.add_index("vector", index_type="AUTOINDEX", metric_type="COSINE")
            c.create_collection(name, schema=schema, index_params=idx, consistency_level="Strong")
        c.load_collection(name)
    except RagNotConfigured:
        raise
    except Exception as exc:
        raise StoreError(f"Milvus collection setup failed: {exc}") from exc
    _ready.add(name)
    return name


def _q(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def delete_document(doc_id: str, key: Optional[str] = None) -> None:
    name = collection_name(key)
    c = _get_client()
    try:
        if c.has_collection(name):
            c.delete(name, filter=f'doc_id == "{_q(doc_id)}"')
    except Exception as exc:
        raise StoreError(f"Couldn't remove the document's vectors: {exc}") from exc


def add_chunks(org_id: str, doc_id: str, title: str, rows: list[dict], vectors: list[list[float]]) -> None:
    name = ensure_collection()
    c = _get_client()
    data = [
        {
            "id": f"{doc_id}:{r['index']}",
            "org_id": org_id,
            "doc_id": doc_id,
            "chunk_index": r["index"],
            "title": title[:500],
            "locator": (r["locator"] or "")[:250],
            "text": r["text"][:8000],
            "vector": v,
        }
        for r, v in zip(rows, vectors)
    ]
    try:
        for i in range(0, len(data), 200):
            c.upsert(name, data=data[i:i + 200])
    except Exception as exc:
        raise StoreError(f"Couldn't store the document's vectors: {exc}") from exc


def search(vector: list[float], org_ids: Optional[list[str]], doc_ids: Optional[list[str]], limit: int,
           exclude_doc_ids: Optional[list[str]] = None) -> list[dict]:
    """Nearest chunks. org_ids None = every organization (superuser only; the caller decides)."""
    name = ensure_collection()
    c = _get_client()
    clauses = []
    if org_ids is not None:
        if not org_ids:
            return []
        clauses.append("org_id in [" + ", ".join(f'"{_q(o)}"' for o in org_ids) + "]")
    if doc_ids:
        clauses.append("doc_id in [" + ", ".join(f'"{_q(d)}"' for d in doc_ids) + "]")
    if exclude_doc_ids:
        clauses.append("doc_id not in [" + ", ".join(f'"{_q(d)}"' for d in exclude_doc_ids) + "]")
    try:
        res = c.search(name, data=[vector], limit=limit, filter=" and ".join(clauses), output_fields=_FIELDS,
                       search_params={"metric_type": "COSINE"})
    except Exception as exc:
        raise StoreError(f"Search failed: {exc}") from exc
    hits = []
    for h in (res[0] if res else []):
        ent = h.get("entity", {})
        hits.append({**{k: ent.get(k) for k in _FIELDS}, "score": float(h.get("distance", 0.0))})
    return hits


def healthy() -> tuple[bool, str]:
    try:
        _get_client().list_collections()
        return True, ""
    except RagNotConfigured as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"Milvus isn't reachable: {exc}"


def reset_for_tests() -> None:
    global _client
    with _lock:
        _client = None
    _ready.clear()

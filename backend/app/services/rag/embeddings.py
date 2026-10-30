"""Text -> vector. The provider is chosen by RAG_EMBED_PROVIDER:

  openai     any OpenAI-compatible /embeddings endpoint (OpenAI, Azure OpenAI, Ollama, vLLM, TEI ...)
  fastembed  a local ONNX model (pip install fastembed); RAG_EMBED_MODEL e.g. BAAI/bge-small-en-v1.5
  hash       deterministic keyword hashing - development / tests only, no model needed, weak search quality

`embed_key()` identifies provider + model + dimension; vectors from different keys are never mixed (each key has its
own Milvus collection), so changing the model just means re-indexing the documents."""
import hashlib
import logging
import math
import re
import threading
import time
from typing import Optional

import httpx

from app.core.config import settings

log = logging.getLogger("tsheet.rag")


class RagNotConfigured(Exception):
    """RAG is switched off or its embedding model isn't set up; the message tells the admin what to do."""


class EmbeddingError(Exception):
    """The embedding service failed (unreachable, bad status, wrong response)."""


_lock = threading.Lock()
_dim: Optional[int] = None
_fast = None


def provider() -> str:
    return (settings.RAG_EMBED_PROVIDER or "").strip().lower()


def configured() -> bool:
    p = provider()
    if p == "openai":
        return bool(settings.RAG_EMBED_BASE_URL.strip() or settings.RAG_EMBED_API_KEY.strip())
    return p in ("fastembed", "hash")


def check_configured() -> None:
    if not settings.RAG_ENABLED:
        raise RagNotConfigured("Document search is switched off (RAG_ENABLED=false).")
    p = provider()
    if not p:
        raise RagNotConfigured("No embedding model is set up. Set RAG_EMBED_PROVIDER (openai, fastembed) and its model in the backend .env.")
    if p not in ("openai", "fastembed", "hash"):
        raise RagNotConfigured(f"Unknown RAG_EMBED_PROVIDER '{p}'. Use openai, fastembed or hash.")
    if not configured():
        raise RagNotConfigured("RAG_EMBED_PROVIDER=openai needs RAG_EMBED_BASE_URL (or RAG_EMBED_API_KEY for api.openai.com).")


def _hash_dim() -> int:
    return settings.RAG_EMBED_DIM or 384


def _tok(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _hash_embed(texts: list[str]) -> list[list[float]]:
    dim = _hash_dim()
    out = []
    for t in texts:
        v = [0.0] * dim
        toks = _tok(t)
        for w in toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]:
            h = int.from_bytes(hashlib.blake2b(w.encode(), digest_size=8).digest(), "big")
            v[h % dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out


def _openai_url() -> str:
    base = (settings.RAG_EMBED_BASE_URL.strip() or "https://api.openai.com/v1").rstrip("/")
    return base + "/embeddings"


def _openai_embed(texts: list[str]) -> list[list[float]]:
    headers = {"Content-Type": "application/json"}
    if settings.RAG_EMBED_API_KEY:
        headers["Authorization"] = f"Bearer {settings.RAG_EMBED_API_KEY}"
    body = {"model": settings.RAG_EMBED_MODEL, "input": texts}
    if settings.RAG_EMBED_DIM and "text-embedding-3" in settings.RAG_EMBED_MODEL:
        body["dimensions"] = settings.RAG_EMBED_DIM
    last = None
    for attempt in range(3):
        try:
            r = httpx.post(_openai_url(), json=body, headers=headers, timeout=settings.RAG_EMBED_TIMEOUT_SECONDS)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise EmbeddingError(f"The embedding service answered HTTP {r.status_code}: {r.text[:200]}")
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            vecs = [d["embedding"] for d in data]
            if len(vecs) != len(texts):
                raise EmbeddingError("The embedding service returned the wrong number of vectors.")
            return vecs
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            last = type(exc).__name__
            time.sleep(1.5 * (attempt + 1))
    raise EmbeddingError(f"The embedding service couldn't be reached ({last}).")


def _fastembed(texts: list[str]) -> list[list[float]]:
    global _fast
    with _lock:
        if _fast is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:
                raise RagNotConfigured("RAG_EMBED_PROVIDER=fastembed needs: pip install fastembed") from exc
            _fast = TextEmbedding(model_name=settings.RAG_EMBED_MODEL or "BAAI/bge-small-en-v1.5")
    return [list(map(float, v)) for v in _fast.embed(texts)]


def embed(texts: list[str]) -> list[list[float]]:
    """Embeds in batches; every vector is L2-normalised so cosine similarity is a plain dot product."""
    check_configured()
    out: list[list[float]] = []
    step = max(settings.RAG_EMBED_BATCH, 1)
    for i in range(0, len(texts), step):
        batch = [t[:8000] for t in texts[i:i + step]]
        p = provider()
        vecs = _hash_embed(batch) if p == "hash" else _fastembed(batch) if p == "fastembed" else _openai_embed(batch)
        for v in vecs:
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
    return out


def dimension() -> int:
    """Vector size: RAG_EMBED_DIM when set, else detected once by embedding a probe string."""
    global _dim
    if provider() == "hash":
        return _hash_dim()
    if settings.RAG_EMBED_DIM:
        return settings.RAG_EMBED_DIM
    if _dim is None:
        _dim = len(embed(["dimension probe"])[0])
    return _dim


def embed_key() -> str:
    safe = re.sub(r"[^a-zA-Z0-9]+", "_", f"{provider()}_{settings.RAG_EMBED_MODEL if provider() != 'hash' else 'hash'}").strip("_").lower()
    return f"{safe}_{dimension()}"[:150]

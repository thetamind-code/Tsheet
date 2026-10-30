"""Chat model for answering. Any OpenAI-compatible endpoint: RAG_LLM_* first, else the Insights model (INSIGHTS_LLM_*)."""
import logging
from typing import Optional

import httpx

from app.core.config import settings

log = logging.getLogger("tsheet.rag")


class LlmUnavailable(Exception):
    pass


def _cfg() -> tuple[str, str, str]:
    base = (settings.RAG_LLM_BASE_URL or settings.INSIGHTS_LLM_BASE_URL).strip().rstrip("/")
    model = settings.RAG_LLM_MODEL.strip() or settings.INSIGHTS_LLM_MODEL
    key = settings.RAG_LLM_API_KEY or settings.INSIGHTS_LLM_API_KEY
    return base, model, key


def available() -> bool:
    return bool(_cfg()[0])


def chat(messages: list[dict], *, max_tokens: Optional[int] = None, temperature: float = 0.1) -> str:
    base, model, key = _cfg()
    if not base:
        raise LlmUnavailable("No answering model is configured.")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = {"model": model, "messages": messages, "temperature": temperature,
            "max_tokens": max_tokens or settings.RAG_LLM_MAX_TOKENS, "stream": False}
    try:
        r = httpx.post(f"{base}/chat/completions", json=body, headers=headers, timeout=settings.RAG_LLM_TIMEOUT_SECONDS)
    except httpx.TimeoutException:
        raise LlmUnavailable(f"The model took longer than {settings.RAG_LLM_TIMEOUT_SECONDS}s to answer.")
    except httpx.HTTPError as exc:
        raise LlmUnavailable(f"Couldn't reach the model ({type(exc).__name__}).")
    if r.status_code >= 400:
        raise LlmUnavailable(f"The model server answered {r.status_code}.")
    try:
        text = r.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise LlmUnavailable("The model's answer had an unexpected shape.")
    return (text or "").strip()

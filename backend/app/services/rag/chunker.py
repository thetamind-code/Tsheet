"""Splits parsed segments into overlapping, sentence-aware chunks of about RAG_CHUNK_CHARS characters.
Tiny neighbouring segments are merged so a chunk carries enough context; every chunk remembers its source location."""
import re
from dataclasses import dataclass

from app.core.config import settings
from app.services.rag.parsers import Segment

_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


@dataclass
class Chunk:
    index: int
    text: str
    locator: str


def _pieces(text: str, limit: int) -> list[str]:
    """Paragraphs, falling back to sentences, then hard cuts, so no piece exceeds `limit`."""
    out = []
    for para in re.split(r"\n{2,}", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= limit:
            out.append(para)
            continue
        cur = ""
        for s in _SENT.split(para):
            while len(s) > limit:  # no punctuation to cut on (tables, code, long rows)
                cut = s.rfind(" ", 0, limit)
                cut = cut if cut > limit // 2 else limit
                if cur:
                    out.append(cur)
                    cur = ""
                out.append(s[:cut].strip())
                s = s[cut:].strip()
            if cur and len(cur) + len(s) + 1 > limit:
                out.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            out.append(cur)
    return out


def _span(locs: list[str]) -> str:
    locs = [l for l in dict.fromkeys(locs) if l]
    if not locs:
        return ""
    return locs[0] if len(locs) == 1 else f"{locs[0]} to {locs[-1]}"


def chunk(segments: list[Segment]) -> list[Chunk]:
    limit = max(settings.RAG_CHUNK_CHARS, 300)
    overlap = min(max(settings.RAG_CHUNK_OVERLAP, 0), limit // 3)
    chunks: list[Chunk] = []
    buf, locs = "", []

    def emit():
        nonlocal buf, locs
        text = buf.strip()
        if text:
            chunks.append(Chunk(len(chunks), text, _span(locs)))
        # carry the tail forward so an answer split across a boundary is still found whole in one chunk
        tail = ""
        if overlap and text:
            tail = text[-overlap:]
            sp = tail.find(" ")
            tail = tail[sp + 1:] if 0 <= sp < len(tail) - 1 else tail
        buf, locs = tail, locs[-1:] if tail else []

    for seg in segments:
        for piece in _pieces(seg.text, limit):
            if buf and len(buf) + len(piece) + 2 > limit:
                emit()
            buf = f"{buf}\n\n{piece}" if buf else piece
            locs.append(seg.locator)
    # final flush; avoid emitting a chunk that is only the carried-over overlap
    if buf.strip() and (not chunks or len(buf.strip()) > overlap + 20 or len(chunks) == 0):
        emit()
    return chunks

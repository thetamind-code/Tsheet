"""Turns an uploaded file into text segments, each tagged with where it came from (page / sheet / section).

Supported: .pdf (text layer; scanned images are not OCR'd), .txt, .docx, .xlsx. Files are validated by their
signature as well as their extension, and the zip-based formats are checked for decompression bombs."""
import io
import re
import zipfile
from dataclasses import dataclass
from typing import Optional

from app.core.config import settings

ALLOWED = {"pdf", "txt", "docx", "xlsx"}
_MAX_UNZIPPED = 300 * 1024 * 1024  # a docx/xlsx that expands past this is refused


class ParseError(Exception):
    """The file can't be used; the message is shown to the admin as is."""


@dataclass
class Segment:
    text: str
    locator: str  # "Page 3", "Sheet 'Budget' rows 2-41", "Section: Leave policy", ""
    page: int = 0


def file_type(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED:
        raise ParseError("Only PDF, TXT, DOCX and XLSX files can be added.")
    return ext


def verify_signature(kind: str, data: bytes) -> None:
    if not data:
        raise ParseError("The file is empty.")
    if kind == "pdf" and not data[:1024].lstrip().startswith(b"%PDF"):
        raise ParseError("This doesn't look like a PDF file.")
    if kind in ("docx", "xlsx"):
        if not data.startswith(b"PK"):
            raise ParseError(f"This doesn't look like a valid .{kind} file.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > _MAX_UNZIPPED:
                    raise ParseError("The file expands to an unreasonable size.")
                names = set(z.namelist())
        except zipfile.BadZipFile:
            raise ParseError(f"This doesn't look like a valid .{kind} file.")
        need = "word/document.xml" if kind == "docx" else "xl/workbook.xml"
        if need not in names:
            raise ParseError(f"This doesn't look like a valid .{kind} file.")
    if kind == "txt" and b"\x00" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ParseError("This doesn't look like a text file.")


_WS = re.compile(r"[ \t ]+")


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = "\n".join(_WS.sub(" ", ln).strip() for ln in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse(kind: str, data: bytes) -> tuple[list[Segment], int]:
    """Returns (segments, page_count). page_count is pages / sheets / sections, whichever applies."""
    verify_signature(kind, data)
    try:
        if kind == "pdf":
            return _pdf(data)
        if kind == "docx":
            return _docx(data)
        if kind == "xlsx":
            return _xlsx(data)
        return _txt(data)
    except ParseError:
        raise
    except Exception as exc:  # corrupt files raise all sorts of library-specific errors
        raise ParseError(f"The file couldn't be read ({type(exc).__name__}). It may be corrupt or protected.") from exc


def _pdf(data: bytes) -> tuple[list[Segment], int]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise ParseError("The PDF is password protected.")
        except ParseError:
            raise
        except Exception:
            raise ParseError("The PDF is password protected.")
    n = len(reader.pages)
    if n > settings.RAG_MAX_PAGES:
        raise ParseError(f"The PDF has {n} pages; the limit is {settings.RAG_MAX_PAGES}.")
    segs = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = _clean(page.extract_text() or "")
        except Exception:
            text = ""  # one bad page shouldn't lose the whole document
        if text:
            segs.append(Segment(text, f"Page {i}", i))
    if not segs:
        raise ParseError("No text could be extracted. If this is a scanned document, run OCR on it first.")
    return segs, n


def _txt(data: bytes) -> tuple[list[Segment], int]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    text = _clean(text)
    if not text:
        raise ParseError("The file has no text.")
    return [Segment(text, "")], 1


def _docx(data: bytes) -> tuple[list[Segment], int]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    segs: list[Segment] = []
    heading = ""
    buf: list[str] = []
    sections = 0

    def flush():
        nonlocal buf, sections
        text = _clean("\n".join(buf))
        if text:
            sections += 1
            segs.append(Segment(text, f"Section: {heading}" if heading else ""))
        buf = []

    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            text = p.text.strip()
            if not text:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            if style.lower().startswith(("heading", "title")):
                flush()
                heading = text[:120]
                buf.append(text)
            else:
                buf.append(text)
        elif tag == "tbl":
            t = Table(child, doc)
            for row in t.rows:
                cells, seen = [], set()
                for c in row.cells:  # merged cells repeat; keep each once
                    if id(c._tc) in seen:
                        continue
                    seen.add(id(c._tc))
                    v = c.text.strip().replace("\n", " ")
                    if v:
                        cells.append(v)
                if cells:
                    buf.append(" | ".join(cells))
    flush()
    if not segs:
        raise ParseError("The document has no text.")
    return segs, max(sections, 1)


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if hasattr(v, "isoformat"):
        try:
            return v.date().isoformat() if hasattr(v, "date") and (v.hour, v.minute, v.second) == (0, 0, 0) else v.isoformat(sep=" ")
        except Exception:
            return str(v)
    return str(v).strip()


def _xlsx(data: bytes) -> tuple[list[Segment], int]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    segs: list[Segment] = []
    sheets = 0
    try:
        for ws in wb.worksheets:
            header: Optional[list[str]] = None
            lines: list[str] = []
            first_row = last_row = 0
            size = 0
            produced = False

            def flush():
                nonlocal lines, size, produced
                if lines:
                    produced = True
                    segs.append(Segment("\n".join(lines), f"Sheet '{ws.title}' rows {first_row}-{last_row}"))
                lines, size = [], 0

            for n, row in enumerate(ws.iter_rows(values_only=True), start=1):
                if n > settings.RAG_MAX_XLSX_ROWS:
                    break
                vals = [_cell(v) for v in row]
                if not any(vals):
                    continue
                if header is None:
                    header = [v or f"Column {i + 1}" for i, v in enumerate(vals)]
                    continue
                parts = [f"{header[i] if i < len(header) else f'Column {i + 1}'}: {v}" for i, v in enumerate(vals) if v]
                line = f"Row {n}: " + "; ".join(parts)
                if not lines:
                    first_row = n
                lines.append(line)
                last_row = n
                size += len(line)
                if size >= settings.RAG_CHUNK_CHARS:
                    flush()
            flush()
            if header is not None and not produced:  # a sheet with a header row only
                segs.append(Segment("Columns: " + ", ".join(header), f"Sheet '{ws.title}'"))
                produced = True
            if produced:
                sheets += 1
    finally:
        wb.close()
    if not segs:
        raise ParseError("The workbook has no data.")
    return segs, sheets

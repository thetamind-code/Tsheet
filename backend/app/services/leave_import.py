"""Reads and validates leave rows from an .xlsx file, and builds the download template."""
import io
import re
from datetime import date, datetime

from openpyxl import Workbook, load_workbook

from app.core.leave_config import LEAVE_TYPES, MAX_IMPORT_BYTES, MAX_IMPORT_ROWS
from app.models.leave import ImportRow, LeaveOut
from app.services.leave_rules import ranges_conflict, working_days

HEADERS = {
    "from": {"datefrom", "from", "startdate", "start", "fromdate"},
    "to": {"dateto", "to", "enddate", "end", "todate"},
    "type": {"leavetype", "type", "leave"},
    "part": {"daypart", "part", "duration", "session", "halfday"},
    "reason": {"reason", "notes", "remarks", "comment", "comments"},
}


class ImportFileError(ValueError):
    """The file as a whole cannot be used (not an xlsx, missing columns, too large)."""


def _norm(v) -> str:
    return re.sub(r"[^a-z0-9]", "", str(v).lower()) if v is not None else ""


def _to_date(v):
    """Returns (date | None, ok). An empty cell gives (None, True)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, True
    if isinstance(v, datetime):
        return v.date(), True
    if isinstance(v, date):
        return v, True
    s = str(v).strip()
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    parts = (m.group(1), m.group(2), m.group(3)) if m else None
    if not parts:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s)  # day first
        parts = (m.group(3), m.group(2), m.group(1)) if m else None
    if not parts:
        return None, False
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2])), True
    except ValueError:
        return None, False


def _to_type(v):
    s = re.sub(r"leave$", "", _norm(v))
    if not s:
        return None
    if s in LEAVE_TYPES:
        return s
    if s in {"compoff", "compensatoryoff"}:
        return "comp"
    if s in {"pl", "earned", "privilege"}:
        return "annual"
    return None


def _to_part(v):
    s = _norm(v)
    if s in {"", "full", "fullday", "1"}:
        return "full"
    if s in {"first", "firsthalf", "fh", "am", "morning", "h1"}:
        return "first"
    if s in {"second", "secondhalf", "sh", "pm", "afternoon", "h2"}:
        return "second"
    return None


def parse_leave_workbook(data: bytes, existing: list[LeaveOut]) -> list[ImportRow]:
    """Validates every row against the sheet itself and against the employee's existing leaves."""
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportFileError("File is larger than 2 MB")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ImportFileError("This is not a valid .xlsx file")
    rows_iter = wb.worksheets[0].iter_rows(values_only=True)
    header = next(rows_iter, None)
    if not header:
        raise ImportFileError("The first sheet is empty")
    idx = {k: next((i for i, h in enumerate(header) if _norm(h) in names), None) for k, names in HEADERS.items()}
    if idx["from"] is None or idx["type"] is None:
        raise ImportFileError("Add 'Date From' and 'Leave Type' columns in the first row")

    def cell(r, key):
        i = idx[key]
        return r[i] if i is not None and i < len(r) else None

    out: list[ImportRow] = []
    accepted: list[ImportRow] = []
    for n, r in enumerate(rows_iter, start=2):
        if all(c is None or str(c).strip() == "" for c in r):
            continue
        if len(out) >= MAX_IMPORT_ROWS:
            raise ImportFileError(f"A file can hold at most {MAX_IMPORT_ROWS} rows")
        row = ImportRow(row=n)
        f, f_ok = _to_date(cell(r, "from"))
        t, t_ok = _to_date(cell(r, "to"))
        reason = cell(r, "reason")
        row.reason = str(reason).strip()[:120] or None if reason not in (None, "") else None
        row.leave_type = _to_type(cell(r, "type"))
        part = _to_part(cell(r, "part"))
        row.from_date, row.to_date = f, (t or f)

        if f is None or not f_ok:
            row.error = "Invalid Date From"
        elif not t_ok:
            row.error = "Invalid Date To"
        elif row.leave_type is None:
            row.error = "Unknown leave type"
        elif part is None:
            row.error = "Unknown day part"
        elif row.to_date < f:
            row.error = "End before start"
        else:
            row.day_part = part if f == row.to_date else "full"
            row.days = working_days(f, row.to_date, row.day_part)
            if row.days == 0:
                row.error = "No working days"
            elif any(ranges_conflict(f, row.to_date, row.day_part, e.from_date, e.to_date, e.day_part) for e in existing):
                row.error = "Overlaps existing leave"
            elif any(ranges_conflict(f, row.to_date, row.day_part, a.from_date, a.to_date, a.day_part) for a in accepted):
                row.error = "Overlaps another row in this file"
        if row.error:
            row.days = None
        else:
            accepted.append(row)
        out.append(row)
    if not out:
        raise ImportFileError("No leave rows found in the first sheet")
    return out


def build_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Leaves"
    ws.append(["Date From", "Date To", "Leave Type", "Day Part", "Reason"])
    ws.append([date(2026, 11, 6), date(2026, 11, 6), "Casual", "Full", "Personal"])
    ws.append([date(2026, 12, 24), date(2026, 12, 31), "Annual", "Full", "Year-end break"])
    ws.append([date(2026, 11, 20), None, "Sick", "First Half", ""])
    for col, width in zip("ABCDE", (14, 14, 14, 14, 36)):
        ws.column_dimensions[col].width = width
    for r in range(2, 200):
        ws.cell(row=r, column=1).number_format = "yyyy-mm-dd"
        ws.cell(row=r, column=2).number_format = "yyyy-mm-dd"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

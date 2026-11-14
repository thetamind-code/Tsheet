"""Reads holidays from an .xlsx (columns: Date, Holiday Name) and builds the download template."""
import io
from datetime import date

from openpyxl import Workbook, load_workbook

from app.services.leave_import import ImportFileError, _norm, _to_date

MAX_ROWS = 500
MAX_BYTES = 1_000_000
DATE_NAMES = {"date", "holidaydate", "day"}
NAME_NAMES = {"name", "holidayname", "holiday", "description", "occasion"}


def parse(data: bytes, existing: dict[str, str]) -> list[dict]:
    """Rows as {row, date, name, status: new|update|error, error}. `existing` maps ISO date -> current name."""
    if len(data) > MAX_BYTES:
        raise ImportFileError("File is larger than 1 MB")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ImportFileError("This is not a valid .xlsx file")
    it = wb.worksheets[0].iter_rows(values_only=True)
    header = next(it, None)
    if not header:
        raise ImportFileError("The first sheet is empty")
    di = next((i for i, h in enumerate(header) if _norm(h) in DATE_NAMES), None)
    ni = next((i for i, h in enumerate(header) if _norm(h) in NAME_NAMES), None)
    if di is None or ni is None:
        raise ImportFileError("Add 'Date' and 'Holiday Name' columns in the first row")
    out, seen = [], set()
    for n, r in enumerate(it, start=2):
        if all(c is None or str(c).strip() == "" for c in r):
            continue
        if len(out) >= MAX_ROWS:
            raise ImportFileError(f"A file can hold at most {MAX_ROWS} rows")
        d, ok = _to_date(r[di] if di < len(r) else None)
        name = str(r[ni]).strip()[:150] if ni < len(r) and r[ni] is not None else ""
        row = {"row": n, "date": d.isoformat() if d else None, "name": name or None, "status": "new", "error": None}
        if d is None or not ok:
            row["status"], row["error"] = "error", "Invalid date"
        elif not name:
            row["status"], row["error"] = "error", "Missing holiday name"
        elif d.isoformat() in seen:
            row["status"], row["error"] = "error", "Date appears twice in the file"
        else:
            seen.add(d.isoformat())
            if d.isoformat() in existing:
                row["status"] = "update"
        out.append(row)
    return out


def template(rows: list[tuple[date, str]] | None = None, year: int | None = None) -> bytes:
    """Sheet 'Holidays' (Date, Holiday Name) plus a short 'How to use' sheet."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Holidays"
    ws.append(["Date", "Holiday Name"])
    for d, name in (rows or [(date(year or date.today().year, 1, 26), "Republic Day")]):
        ws.append([d, str(name)[:150]])
    for c in ws["A"][1:]:
        c.number_format = "yyyy-mm-dd"
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 40
    ws.freeze_panes = "A2"
    how = wb.create_sheet("How to use")
    for line in (
        "1. Keep the headers in row 1 of the 'Holidays' sheet: Date and Holiday Name.",
        "2. One holiday per row. Dates can be real Excel dates or text like 2026-01-26 or 26/01/2026.",
        "3. Dates that already exist for your organization are renamed; new dates are added. Nothing is deleted.",
        "4. Upload the file with Import .xlsx. You see a preview before anything is saved.",
        f"5. Up to {MAX_ROWS} rows and 1 MB per file.",
    ):
        how.append([line])
    how.column_dimensions["A"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

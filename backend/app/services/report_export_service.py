"""
Builds the downloads behind "Export all charts" on the Advanced Insights and
Reporting page.

The page already holds the numbers behind every chart, so the browser sends them
here (one "sheet" per chart) and this turns them into:

  * an Excel workbook — an Overview with links, one formatted sheet per chart
    (title, banded table, totals and a native chart in the app's colours) and an
    "All data" sheet, one tidy table that Tableau / Power BI can load directly;
  * a .zip of CSV files, one table per chart;
  * a .zip of JSON files, one table per chart.
"""
import csv
import json
import re
import zipfile
from io import BytesIO, StringIO
from typing import Union

from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.chart.marker import DataPoint, Marker
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.text import CharacterProperties, Font as DFont, Paragraph, ParagraphProperties, RichTextProperties
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

Cell = Union[str, int, float, None]

# Same palette as the charts on the page.
NAVY = "1F3558"
SERIES = ["2A78D6", "EB6834", "1BAF7A", "EDA100", "E87BA4", "4A3AA7"]
SECTION_TAB = {"Projects": "2A78D6", "Users": "1BAF7A", "Project Assignments": "EDA100", "Timesheets": "EB6834"}
INK = "1B2437"
SOFT = "6B7384"
LINE = "D9DDE5"
BAND = "F4F6FA"

_BAD_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")
_thin = Side(style="thin", color=LINE)
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
HEADER_FILL = PatternFill("solid", fgColor=NAVY)
FONT = "Calibri"


# ------------------------------------------------------------------ helpers

def _sheet_name(raw: str, used: set[str]) -> str:
    base = _BAD_SHEET_CHARS.sub(" ", raw).strip()[:31] or "Chart"
    name, n = base, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name = base[: 31 - len(suffix)] + suffix
        n += 1
    used.add(name.lower())
    return name


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "chart"


def _is_num(v: Cell) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _num_format(unit: str, values: list[Cell]) -> str:
    if unit == "h" or any(isinstance(v, float) and not float(v).is_integer() for v in values):
        return "#,##0.0"
    return "#,##0"


def tidy_rows(sheets: list[dict]) -> list[list[Cell]]:
    """Long format: one record per (chart, category, measure)."""
    out: list[list[Cell]] = []
    for s in sheets:
        cols = s["columns"]
        for row in s["rows"]:
            for j in range(1, len(cols)):
                out.append([s.get("section") or "", s["title"], row[0] if row else None, cols[j], row[j] if j < len(row) else None])
    return out


def _title_font(size: int = 1200, bold: bool = True, color: str = INK) -> RichText:
    cp = CharacterProperties(sz=size, b=bold, solidFill=color, latin=DFont(typeface=FONT))
    return RichText(bodyPr=RichTextProperties(), p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])


def _text_props(size: int = 900, color: str = SOFT) -> RichText:
    cp = CharacterProperties(sz=size, solidFill=color, latin=DFont(typeface=FONT))
    return RichText(bodyPr=RichTextProperties(), p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])


def _axis_style(axis, *, grid: bool, number_format: str | None = None) -> None:
    axis.delete = False
    axis.txPr = _text_props()
    axis.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill=LINE))
    if grid:
        axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E8EBF1"))
    else:
        axis.majorGridlines = None
    if number_format:
        axis.number_format = number_format
        axis.numFmt.sourceLinked = False


# ------------------------------------------------------------------- charts

def _add_chart(ws, s: dict, header_row: int, first: int, last: int, ncols: int, unit: str) -> None:
    """A native Excel chart over the sheet's table (categories in column A), styled to match the app."""
    kind = s.get("kind") or "hbar"
    cats = Reference(ws, min_col=1, min_row=first, max_row=last)
    n = last - first + 1
    fmt = "#,##0.0" if unit == "h" else "#,##0"

    if kind == "donut":
        chart = DoughnutChart()
        chart.holeSize = 58
        data = Reference(ws, min_col=2, min_row=header_row, max_row=last)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        ser = chart.series[0]
        for i in range(n):
            pt = DataPoint(idx=i)
            pt.graphicalProperties = GraphicalProperties(solidFill=SERIES[i % len(SERIES)], ln=LineProperties(solidFill="FFFFFF", w=19050))
            ser.dPt.append(pt)
        ser.dLbls = DataLabelList()
        ser.dLbls.showPercent = True
        for flag in ("showVal", "showCatName", "showSerName", "showLegendKey", "showLeaderLines"):
            setattr(ser.dLbls, flag, False)
        ser.dLbls.txPr = _title_font(900, True, "FFFFFF")
        chart.legend.position = "r"
        chart.legend.txPr = _text_props(1000, INK)
    elif kind == "line":
        chart = LineChart()
        data = Reference(ws, min_col=2, max_col=ncols, min_row=header_row, max_row=last)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        for i, ser in enumerate(chart.series):
            color = SERIES[i % len(SERIES)]
            ser.smooth = False
            ser.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill=color, w=28575))
            ser.marker = Marker(symbol="circle", size=7)
            ser.marker.graphicalProperties = GraphicalProperties(solidFill=color, ln=LineProperties(solidFill="FFFFFF", w=12700))
        _axis_style(chart.x_axis, grid=False)
        _axis_style(chart.y_axis, grid=True, number_format=fmt)
        chart.legend.position = "b"
        chart.legend.txPr = _text_props(1000, INK)
    else:
        chart = BarChart()
        chart.type = "bar" if kind == "hbar" else "col"
        chart.gapWidth = 55
        data = Reference(ws, min_col=2, max_col=ncols, min_row=header_row, max_row=last)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        for i, ser in enumerate(chart.series):
            color = NAVY if ncols == 2 else SERIES[i % len(SERIES)]
            ser.graphicalProperties = GraphicalProperties(solidFill=color, ln=LineProperties(noFill=True))
            ser.invertIfNegative = False
            ser.dLbls = DataLabelList()
            ser.dLbls.showVal = True
            for flag in ("showCatName", "showSerName", "showLegendKey", "showPercent"):
                setattr(ser.dLbls, flag, False)
            ser.dLbls.numFmt = fmt
            ser.dLbls.txPr = _text_props(900, INK)
        if kind == "hbar":
            chart.x_axis.scaling.orientation = "maxMin"  # first row on top, as on the page
        _axis_style(chart.x_axis, grid=False)
        _axis_style(chart.y_axis, grid=True, number_format=fmt)
        if kind == "hbar":
            chart.y_axis.crosses = "max"  # keep the value axis at the bottom after flipping
        if ncols == 2:
            chart.legend = None
        else:
            chart.legend.position = "b"
            chart.legend.txPr = _text_props(1000, INK)

    chart.title = s["title"]
    chart.title.tx.rich.p[0].pPr = ParagraphProperties(defRPr=CharacterProperties(sz=1300, b=True, solidFill=INK, latin=DFont(typeface=FONT)))
    chart.title.overlay = False
    chart.roundedCorners = False
    chart.graphical_properties = GraphicalProperties(solidFill="FFFFFF", ln=LineProperties(solidFill=LINE))
    chart.height = 9.5
    chart.width = 18
    ws.add_chart(chart, f"{get_column_letter(ncols + 2)}{header_row}")


# ------------------------------------------------------------------ workbook

def _style_table(ws, header_row: int, ncols: int, nrows: int, num_cols: list[int], fmt: str, total_row: int | None) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(row=header_row, column=c)
        cell.font = Font(name=FONT, bold=True, color="FFFFFF", size=11)
        cell.fill = HEADER_FILL
        cell.border = BORDER
        cell.alignment = Alignment(vertical="center", horizontal="right" if c in num_cols else "left", wrap_text=True, indent=1 if c == 1 else 0)
    ws.row_dimensions[header_row].height = 24
    for i in range(nrows):
        r = header_row + 1 + i
        for c in range(1, ncols + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = Font(name=FONT, size=11, color=INK)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="center", horizontal="right" if c in num_cols else "left", indent=1 if c == 1 else 0)
            if i % 2 == 1:
                cell.fill = PatternFill("solid", fgColor=BAND)
            if c in num_cols:
                cell.number_format = fmt
    if total_row:
        for c in range(1, ncols + 1):
            cell = ws.cell(row=total_row, column=c)
            cell.font = Font(name=FONT, bold=True, size=11, color=INK)
            cell.fill = PatternFill("solid", fgColor="E6EAF2")
            cell.border = Border(left=_thin, right=_thin, top=Side(style="medium", color=NAVY), bottom=_thin)
            cell.alignment = Alignment(vertical="center", horizontal="right" if c in num_cols else "left", indent=1 if c == 1 else 0)
            if c in num_cols:
                cell.number_format = fmt


def _widths(ws, ncols: int, rows: list[list[Cell]], header: list[str], minimum: int = 12, maximum: int = 42) -> None:
    for c in range(1, ncols + 1):
        longest = max([len(str(header[c - 1]))] + [len(f"{r[c-1]:,.1f}" if isinstance(r[c-1], float) else str(r[c-1] if r[c-1] is not None else "")) for r in rows if len(r) >= c])
        ws.column_dimensions[get_column_letter(c)].width = min(max(longest + 4, minimum), maximum)


def _page_setup(ws) -> None:
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def build_workbook(sheets: list[dict], generated_on: str) -> bytes:
    wb = Workbook()
    used: set[str] = set()

    overview = wb.active
    overview.title = _sheet_name("Overview", used)
    names: list[str] = []

    # --- one formatted sheet per chart
    for s in sheets:
        ws = wb.create_sheet(_sheet_name(s["title"], used))
        names.append(ws.title)
        cols, rows = s["columns"], [list(r) + [None] * (len(s["columns"]) - len(r)) for r in s["rows"]]
        ncols, unit = len(cols), s.get("unit") or ""
        num_cols = [j + 1 for j in range(1, ncols)]
        fmt = _num_format(unit, [v for r in rows for v in r[1:]])
        section = s.get("section") or ""
        ws.sheet_properties.tabColor = SECTION_TAB.get(section, NAVY)
        _page_setup(ws)

        ws["A1"] = s["title"]
        ws["A1"].font = Font(name=FONT, bold=True, size=18, color=NAVY)
        sub = " · ".join(x for x in (section, s.get("subtitle") or "") if x)
        ws["A2"] = sub
        ws["A2"].font = Font(name=FONT, size=11, color=SOFT)
        ws["A3"] = "← Overview"
        ws["A3"].hyperlink = f"#'{overview.title}'!A1"
        ws["A3"].font = Font(name=FONT, size=10, color="2A78D6", underline="single")
        ws.row_dimensions[1].height = 28

        header_row = 5
        ws.append([])  # keep openpyxl's cursor past the title block
        for c, h in enumerate(cols, start=1):
            ws.cell(row=header_row, column=c, value=h)
        for i, r in enumerate(rows):
            for c, v in enumerate(r, start=1):
                ws.cell(row=header_row + 1 + i, column=c, value=v)
        last = header_row + len(rows)
        # A total row only where the measures add up (counts / hours by category).
        total_row = None
        if rows and s.get("kind") in ("donut", "hbar", "column") and ncols == 2 and all(_is_num(r[1]) for r in rows):
            total_row = last + 1
            ws.cell(row=total_row, column=1, value="Total")
            ws.cell(row=total_row, column=2, value=f"=SUM(B{header_row + 1}:B{last})")
        _style_table(ws, header_row, ncols, len(rows), num_cols, fmt, total_row)
        _widths(ws, ncols, rows + [["Total"] + [None] * (ncols - 1)] if total_row else rows, cols)
        ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 26)
        ws.freeze_panes = ws.cell(row=header_row + 1, column=1)

        if rows:
            _add_chart(ws, s, header_row, header_row + 1, last, ncols, unit)
        else:
            ws.cell(row=header_row + 1, column=1, value="No data for this chart yet.").font = Font(name=FONT, italic=True, color=SOFT)

    # --- "All data": one tidy table for Tableau / Power BI
    all_ws = wb.create_sheet(_sheet_name("All data", used))
    tidy = tidy_rows(sheets)
    head = ["Section", "Chart", "Category", "Measure", "Value"]
    all_ws.append(head)
    for r in tidy:
        all_ws.append(r)
    _style_table(all_ws, 1, 5, len(tidy), [5], "#,##0.0##", None)
    _widths(all_ws, 5, tidy, head, 12, 40)
    all_ws.freeze_panes = "A2"
    all_ws.auto_filter.ref = f"A1:E{max(len(tidy) + 1, 2)}"
    all_ws.sheet_properties.tabColor = "6B7384"
    _page_setup(all_ws)

    # --- overview with links
    ov = overview
    ov.sheet_properties.tabColor = NAVY
    _page_setup(ov)
    ov["A1"] = "Advanced Insights and Reporting"
    ov["A1"].font = Font(name=FONT, bold=True, size=20, color=NAVY)
    ov["A2"] = f"Exported {generated_on}  ·  Tsheet"
    ov["A2"].font = Font(name=FONT, size=11, color=SOFT)
    ov.row_dimensions[1].height = 32
    head = ["Section", "Chart", "Rows", "Sheet"]
    for c, h in enumerate(head, start=1):
        ov.cell(row=4, column=c, value=h)
    for i, (s, name) in enumerate(zip(sheets, names)):
        r = 5 + i
        ov.cell(row=r, column=1, value=s.get("section") or "")
        ov.cell(row=r, column=2, value=s["title"])
        ov.cell(row=r, column=3, value=len(s["rows"]))
        link = ov.cell(row=r, column=4, value=f"Open “{name}”")
        link.hyperlink = f"#'{name}'!A1"
    r = 5 + len(sheets)
    ov.cell(row=r, column=1, value="All charts")
    ov.cell(row=r, column=2, value="Every chart in one table (for Tableau / Power BI)")
    ov.cell(row=r, column=3, value=len(tidy))
    ov.cell(row=r, column=4, value="Open “All data”").hyperlink = "#'All data'!A1"
    _style_table(ov, 4, 4, len(sheets) + 1, [3], "#,##0", None)
    for rr in range(5, r + 1):
        ov.cell(row=rr, column=4).font = Font(name=FONT, size=11, color="2A78D6", underline="single")
    ov.column_dimensions["A"].width = 24
    ov.column_dimensions["B"].width = 48
    ov.column_dimensions["C"].width = 10
    ov.column_dimensions["D"].width = 40

    wb.properties.title = "Tsheet — Advanced Insights and Reporting"
    wb.properties.description = f"Exported {generated_on}"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------- CSV / JSON zips

def build_zip(sheets: list[dict], fmt: str, generated_on: str) -> bytes:
    """One file per chart (CSV or JSON), plus an index, in a single .zip."""
    index: list[dict] = []
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, s in enumerate(sheets, start=1):
            fname = f"{i:02d}-{_slug(s['title'])}.{fmt}"
            cols = s["columns"]
            rows = [list(r) + [None] * (len(cols) - len(r)) for r in s["rows"]]
            if fmt == "csv":
                out = StringIO()
                w = csv.writer(out, lineterminator="\r\n")
                w.writerow(cols)
                w.writerows([["" if v is None else v for v in r] for r in rows])
                z.writestr(fname, "﻿" + out.getvalue())  # BOM so Excel reads UTF-8
            else:
                records = [{c: r[j] for j, c in enumerate(cols)} for r in rows]
                z.writestr(fname, json.dumps(records, indent=2, ensure_ascii=False))
            index.append({"Section": s.get("section") or "", "Chart": s["title"], "File": fname, "Rows": len(rows)})
        if fmt == "csv":
            out = StringIO()
            w = csv.DictWriter(out, fieldnames=["Section", "Chart", "File", "Rows"], lineterminator="\r\n")
            w.writeheader()
            w.writerows(index)
            z.writestr("00-index.csv", "﻿" + out.getvalue())
        else:
            z.writestr("00-index.json", json.dumps(index, indent=2, ensure_ascii=False))
    return buf.getvalue()

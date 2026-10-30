"""Reading project data from any source and turning it into canonical project records.

Sources:  file (uploaded at run time) or http (a URL / REST API).   Formats: json, csv, xlsx.
Everything funnels into `SourceData`, then `build_records()` applies the connector's field mapping
and produces the canonical records that `project_import_service.import_records` imports.

SSRF: server-side fetches go through `fetch()`, which refuses non-http(s) URLs and, unless
CONNECTOR_ALLOW_PRIVATE_HOSTS is set, any host that resolves to a private / loopback / link-local address,
re-checking every redirect.
"""
import csv
import io
import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from openpyxl import load_workbook

from app.core.config import settings
from app.gateway.errors import AppError

MAX_PROJECTS = 1000
MAX_BILL_ROWS = 10000
MAX_TASKS = 5000

PROJECT_FIELDS = [
    # key, label, required, hint
    ("name", "Project name", True, "Required. Projects are matched by name."),
    ("project_code", "Project code", False, "Optional. Blank = a PRJ-0001 style code is generated. Must be unique."),
    ("client", "Client", False, ""),
    ("organization", "Organization", False, "Must match an existing organization by name."),
    ("manager_email", "Manager email", False, "An existing manager or admin. Blank = whoever runs the import."),
    ("status", "Status", False, "active, completed or archived (use value mapping for other words)."),
    ("start_date", "Start date", False, "yyyy-mm-dd (or set a date format)."),
    ("end_date", "End date", False, ""),
    ("bill_hours", "Bill hours per day", False, "8 if blank."),
]
BILL_FIELDS = [
    ("bill_code", "Bill code", False, "Created automatically if it doesn't exist yet."),
    ("role", "Project role", False, "Must match an existing project role."),
    ("rate", "Rate", False, "Required for a bill code to be attached."),
    ("description", "Description", False, "Used only when the bill code is created."),
    ("bill_type", "Bill type", False, "billable (default) or non_billable."),
]

TASK_FIELDS = [
    # key, label, required, hint
    ("project", "Project", True, "Required. The project's name; it must already exist. Or set a default project."),
    ("name", "Task name", True, "Required."),
    ("external_id", "Task reference / ID", False, "Used to find the task again on the next import (e.g. a Jira key)."),
    ("description", "Description", False, ""),
    ("type", "Type (task or milestone)", False, "A value containing 'milestone' makes it a milestone."),
    ("status", "Status", False, "todo, in progress, blocked, done or cancelled (use value mapping for other words)."),
    ("owner", "Owner (email or name)", False, "Someone on the project. Otherwise the task has no owner."),
    ("start_date", "Start date", False, "yyyy-mm-dd (or set a date format)."),
    ("due_date", "Due date", False, "Required for a milestone."),
    ("estimated_hours", "Estimated hours", False, "Compared with the hours logged on the task."),
    ("depends_on", "Depends on", False, "Tasks that must finish first: their references or names, separated by commas or semicolons."),
]

_TASK_SYNONYMS = {
    "project": ["project name", "project", "project title", "projectname", "project key", "proj", "project code"],
    "name": ["task name", "task", "name", "title", "summary", "subject", "task title", "issue", "work item"],
    "external_id": ["task id", "id", "key", "issue key", "issue id", "reference", "ref", "task key", "external id", "task code", "task ref"],
    "description": ["description", "details", "notes", "desc", "task description"],
    "type": ["type", "task type", "issue type", "kind", "is milestone", "milestone", "work type"],
    "status": ["status", "state", "task status", "stage"],
    "owner": ["owner email", "assignee email", "assignee", "owner", "assigned to", "assigned to email", "resource email", "resource"],
    "start_date": ["start date", "start", "begin date", "begin", "from date", "from"],
    "due_date": ["due date", "due", "end date", "deadline", "finish date", "end", "target date", "to date", "to"],
    "estimated_hours": ["estimated hours", "estimate", "estimated effort", "planned hours", "original estimate", "effort", "est hours", "hours"],
    "depends_on": ["depends on", "depends", "dependencies", "dependency", "predecessor", "predecessors", "blocked by", "prerequisites", "after"],
}

_SYNONYMS = {
    "project_code": ["project code", "project id", "project key", "project ref", "project reference", "proj code", "projectcode", "prj code"],
    "name": ["project name", "projectname", "project", "name", "title", "project title"],
    "client": ["client", "client name", "customer", "customer name", "account", "account name"],
    "organization": ["organization", "organisation", "org", "organization name", "company", "company name"],
    "manager_email": ["manager email", "manager", "project manager", "pm email", "owner email", "owner", "manager mail"],
    "status": ["status", "state", "project status"],
    "start_date": ["start date", "start", "begin date", "begin", "from date", "from"],
    "end_date": ["end date", "end", "finish date", "due date", "to date", "to"],
    "bill_hours": ["bill hours per day", "bill hours", "hours per day", "billable hours", "bill hours day"],
    "bill_code": ["bill code", "billcode", "code", "billing code", "bill code id"],
    "role": ["role", "project role", "role name", "position"],
    "rate": ["rate", "bill rate", "hourly rate", "price", "amount"],
    "description": ["description", "bill code description", "details", "desc"],
    "bill_type": ["bill type", "billing type", "billable type", "type"],
}


# ------------------------------------------------------------------ data ---

@dataclass
class SourceData:
    """kind 'json': `records` are (nested) dicts. kind 'tabular': `tables` maps a sheet/table name to rows (dicts)."""
    kind: str
    records: list = field(default_factory=list)
    tables: dict = field(default_factory=dict)


def _norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def get_path(obj: Any, path: str) -> Any:
    """'a.b[0].c' -> value (None if missing). For plain column names with dots, an exact key wins."""
    if obj is None or path is None or path == "":
        return None
    if isinstance(obj, dict) and path in obj:
        return obj[path]
    cur = obj
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        if part.startswith("["):
            idx = int(part[1:-1])
            cur = cur[idx] if isinstance(cur, list) and idx < len(cur) else None
        elif isinstance(cur, dict):
            if part in cur:
                cur = cur[part]
            else:  # case-insensitive fallback
                key = next((k for k in cur if str(k).lower() == part.lower()), None)
                cur = cur[key] if key is not None else None
        else:
            return None
        if cur is None:
            return None
    return cur


# ----------------------------------------------------------------- fetch ---

def _check_host(url: str) -> None:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise AppError("The URL must start with http:// or https://.", code="BAD_URL")
    if settings.CONNECTOR_ALLOW_PRIVATE_HOSTS:
        return
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise AppError(f"Couldn't resolve the host '{parts.hostname}'.", code="BAD_URL")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise AppError(
                "That address is on a private network, which connectors can't call. "
                "(An administrator can allow it with CONNECTOR_ALLOW_PRIVATE_HOSTS=true.)",
                code="BLOCKED_HOST",
            )


def _auth_headers(auth: dict) -> tuple[dict, Optional[tuple]]:
    kind = (auth or {}).get("type") or "none"
    if kind == "bearer" and auth.get("token"):
        return {"Authorization": f"Bearer {auth['token']}"}, None
    if kind == "api_key" and auth.get("header_name") and auth.get("value"):
        return {auth["header_name"]: auth["value"]}, None
    if kind == "basic" and auth.get("username"):
        return {}, (auth["username"], auth.get("password") or "")
    return {}, None


def fetch(config: dict, *, params: Optional[dict] = None, url: Optional[str] = None) -> tuple[bytes, str]:
    """GET/POST the connector's URL (or `url` for a follow-up page). Returns (body, content-type)."""
    target = url or (config.get("url") or "").strip()
    if not target:
        raise AppError("Enter the URL to fetch.", code="BAD_URL")
    headers = {"Accept": "application/json, text/csv, */*", "User-Agent": "Tsheet-Connector/1.0"}
    auth_headers, basic = _auth_headers(config.get("auth") or {})
    headers.update({str(k): str(v) for k, v in (config.get("headers") or {}).items() if k})
    headers.update(auth_headers)
    query = {**{str(k): str(v) for k, v in (config.get("query") or {}).items() if k}, **(params or {})}
    method = (config.get("method") or "GET").upper()
    body = config.get("body") if method == "POST" and config.get("body") else None
    limit = settings.CONNECTOR_MAX_FETCH_MB * 1024 * 1024
    try:
        with httpx.Client(timeout=settings.CONNECTOR_TIMEOUT_SECONDS, follow_redirects=False, auth=basic) as client:
            current = target
            for _ in range(4):
                _check_host(current)
                req = client.build_request(method, current, headers=headers, params=query if current == target else None,
                                           json=body if isinstance(body, (dict, list)) else None,
                                           content=body if isinstance(body, str) else None)
                resp = client.send(req, stream=True)
                try:
                    if resp.is_redirect and resp.headers.get("location"):
                        current = urljoin(current, resp.headers["location"])
                        continue
                    if resp.status_code >= 400:
                        raise AppError(f"The source answered {resp.status_code} {resp.reason_phrase}.", code="SOURCE_ERROR", status_code=502)
                    chunks, size = [], 0
                    for chunk in resp.iter_bytes():
                        size += len(chunk)
                        if size > limit:
                            raise AppError(f"The response is larger than {settings.CONNECTOR_MAX_FETCH_MB} MB.", code="TOO_LARGE", status_code=413)
                        chunks.append(chunk)
                    return b"".join(chunks), resp.headers.get("content-type", "")
                finally:
                    resp.close()
            raise AppError("Too many redirects.", code="SOURCE_ERROR", status_code=502)
    except httpx.TimeoutException:
        raise AppError("The source took too long to respond.", code="SOURCE_ERROR", status_code=504)
    except httpx.HTTPError as e:
        raise AppError(f"Couldn't reach the source: {e.__class__.__name__}.", code="SOURCE_ERROR", status_code=502)


# ---------------------------------------------------------------- parsing ---

def _records_from_json(data: Any, path: str = "") -> list:
    if path:
        data = get_path(data, path)
    if isinstance(data, dict) and not path:
        lists = [(k, v) for k, v in data.items() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
        preferred = next((v for k, v in lists if str(k).lower() in ("data", "items", "results", "projects", "records", "rows", "value")), None)
        data = preferred if preferred is not None else (lists[0][1] if lists else [data])
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise AppError("Couldn't find a list of projects in that JSON. Set the 'records path' (e.g. data.projects).", code="BAD_FILE")
    return [r for r in data if isinstance(r, dict)]


def parse_bytes(data: bytes, fmt: str, config: dict, filename: str = "") -> SourceData:
    fmt = (fmt or "auto").lower()
    if fmt == "auto":
        ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
        fmt = {"xlsx": "xlsx", "xlsm": "xlsx", "csv": "csv", "tsv": "csv", "txt": "csv", "json": "json"}.get(ext, "")
        if not fmt:
            head = data[:1].lstrip()
            fmt = "json" if head in (b"{", b"[") else ("xlsx" if data[:2] == b"PK" else "csv")
    if fmt == "json":
        try:
            parsed = json.loads(data.decode("utf-8-sig"))
        except Exception:
            raise AppError("That isn't valid JSON.", code="BAD_FILE")
        return SourceData(kind="json", records=_records_from_json(parsed, (config.get("records_path") or "").strip()))
    if fmt == "csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        delim = config.get("delimiter") or ""
        if not delim:
            try:
                delim = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
            except csv.Error:
                delim = ","
        if delim == "\\t":
            delim = "\t"
        rows = [{(k or "").strip(): v for k, v in r.items() if k and k.strip()} for r in csv.DictReader(io.StringIO(text), delimiter=delim)]
        return SourceData(kind="tabular", tables={"data": rows})
    if fmt == "xlsx":
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise AppError("Couldn't read that Excel file.", code="BAD_FILE")
        tables = {}
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            header = next(it, None)
            if not header:
                continue
            cols = [(str(h).strip() if h is not None else "") for h in header]
            rows = []
            for r in it:
                if any(c not in (None, "") for c in r):
                    rows.append({cols[i]: r[i] for i in range(min(len(cols), len(r))) if cols[i]})
            tables[ws.title] = rows
        return SourceData(kind="tabular", tables=tables)
    raise AppError(f"Unsupported format '{fmt}'.", code="BAD_FILE")


def load_http(config: dict) -> SourceData:
    fmt = (config.get("format") or "json").lower()
    pg = config.get("pagination") or {}
    ptype = pg.get("type") or "none"
    if fmt != "json" or ptype == "none":
        body, ctype = fetch(config)
        if fmt == "json" and "json" not in ctype and body[:1].lstrip() not in (b"{", b"["):
            raise AppError("The source didn't return JSON.", code="BAD_FILE")
        return parse_bytes(body, fmt, config)
    # Paginated JSON: keep asking until a page comes back empty, the cap is hit, or there is no next link.
    max_pages = max(1, min(int(pg.get("max_pages") or 20), 100))
    path = (config.get("records_path") or "").strip()
    all_records: list = []
    next_url: Optional[str] = None
    for page in range(max_pages):
        params: dict = {}
        if ptype == "page":
            params[pg.get("page_param") or "page"] = str(int(pg.get("start_page") if pg.get("start_page") not in (None, "") else 1) + page)
            if pg.get("size_param") and pg.get("page_size"):
                params[pg["size_param"]] = str(pg["page_size"])
        elif ptype == "offset":
            size = int(pg.get("page_size") or 100)
            params[pg.get("offset_param") or "offset"] = str(page * size)
            params[pg.get("limit_param") or "limit"] = str(size)
        body, _ = fetch(config, params=params if (ptype != "next_link" or page == 0) else None, url=next_url)
        try:
            doc = json.loads(body.decode("utf-8-sig"))
        except Exception:
            raise AppError("The source returned something that isn't JSON.", code="BAD_FILE")
        recs = _records_from_json(doc, path) if (doc not in ([], {}) ) else []
        if not recs:
            break
        all_records.extend(recs)
        if len(all_records) > MAX_PROJECTS * 5:
            break
        if ptype == "next_link":
            nxt = get_path(doc, pg.get("next_path") or "next")
            if not nxt or not isinstance(nxt, str):
                break
            next_url = urljoin(config.get("url", ""), nxt)
    return SourceData(kind="json", records=all_records)


# ------------------------------------------------------------- detection ---

def _leaf_paths(obj: Any, prefix: str = "", depth: int = 0) -> tuple[list[str], dict[str, list[str]]]:
    """(scalar field paths, {array-of-objects path: its element field names}) for one record."""
    leaves, arrays = [], {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and depth < 3:
                l, a = _leaf_paths(v, path, depth + 1)
                leaves += l
                arrays.update(a)
            elif isinstance(v, list):
                if v and all(isinstance(x, dict) for x in v):
                    keys: list[str] = []
                    for x in v[:5]:
                        l, _ = _leaf_paths(x, "", depth + 1)
                        keys += [i for i in l if i not in keys]
                    arrays[path] = keys
                else:
                    leaves.append(path)
            else:
                leaves.append(path)
    return leaves, arrays


def _suggest(fields: list[str], keys: list[str], used: Optional[set] = None, synonyms: Optional[dict] = None) -> dict:
    out, taken = {}, set(used or ())
    synonyms = synonyms or _SYNONYMS
    norm = {f: _norm(f.split(".")[-1]) for f in fields}
    for key in keys:
        syn = synonyms[key]
        pick = next((f for f in fields if f not in taken and norm[f] in syn), None)
        if pick is None:
            pick = next((f for f in fields if f not in taken and any(s == norm[f] or (len(s) > 3 and s in norm[f]) for s in syn)), None)
        if pick:
            out[key] = pick
            taken.add(pick)
    return out


def detect(source: SourceData, config: dict, target: str = "projects") -> dict:
    """Fields found in the source plus a suggested mapping."""
    if target == "tasks":
        return _detect_tasks(source)
    pkeys = [k for k, *_ in PROJECT_FIELDS]
    bkeys = [k for k, *_ in BILL_FIELDS]
    mapping: dict = {"fields": {}, "bill_fields": {}}
    notes: list[str] = []
    if source.kind == "tabular":
        sheets = {name: (list(rows[0].keys()) if rows else []) for name, rows in source.tables.items()}
        psheet = next((n for n in sheets if _norm(n) in ("projects", "project", "data")), None) or next(iter(sheets), None)
        bsheet = next((n for n in sheets if n != psheet and "bill" in _norm(n)), None)
        if psheet is None:
            raise AppError("No data found in that source.", code="BAD_FILE")
        pfields = sheets[psheet]
        mapping["fields"] = _suggest(pfields, pkeys)
        mapping["sheet"] = psheet
        if bsheet:
            bfields = sheets[bsheet]
            mapping["bill_sheet"] = bsheet
            mapping["bill_fields"] = _suggest(bfields, bkeys)
            key = _suggest(bfields, ["name"])
            if key.get("name"):
                mapping["bill_project_key"] = key["name"]
        else:
            mapping["bill_fields"] = _suggest(pfields, bkeys, used=set(mapping["fields"].values()))
        rows = source.tables[psheet]
        return {"format": "tabular", "sheets": sheets, "fields": pfields, "bill_sheet_fields": sheets.get(bsheet, []) if bsheet else [],
                "array_paths": {}, "preview": rows[:5], "record_count": len(rows), "suggested_mapping": mapping, "notes": notes}
    leaves: list[str] = []
    arrays: dict = {}
    for rec in source.records[:20]:
        l, a = _leaf_paths(rec)
        leaves += [x for x in l if x not in leaves]
        for k, v in a.items():
            arrays[k] = list(dict.fromkeys(arrays.get(k, []) + v))
    mapping["fields"] = _suggest(leaves, pkeys)
    # a nested array whose element fields look like bill codes
    best = None
    for path, keys in arrays.items():
        sug = _suggest(keys, bkeys)
        if "bill_code" in sug or "rate" in sug:
            best = (path, sug)
            break
    if best:
        mapping["bill_codes_path"] = best[0]
        mapping["bill_fields"] = best[1]
    else:
        mapping["bill_fields"] = _suggest(leaves, bkeys, used=set(mapping["fields"].values()))
    return {"format": "json", "sheets": {}, "fields": leaves, "bill_sheet_fields": [], "array_paths": arrays,
            "preview": source.records[:5], "record_count": len(source.records), "suggested_mapping": mapping, "notes": notes}


def _detect_tasks(source: SourceData) -> dict:
    tkeys = [k for k, *_ in TASK_FIELDS]
    if source.kind == "tabular":
        sheets = {name: (list(rows[0].keys()) if rows else []) for name, rows in source.tables.items()}
        sheet = next((n for n in sheets if _norm(n) in ("tasks", "task", "issues", "work items", "data")), None) or next(iter(sheets), None)
        if sheet is None:
            raise AppError("No data found in that source.", code="BAD_FILE")
        fields = sheets[sheet]
        mapping = {"fields": _suggest(fields, tkeys, synonyms=_TASK_SYNONYMS), "sheet": sheet}
        rows = source.tables[sheet]
        return {"format": "tabular", "sheets": sheets, "fields": fields, "bill_sheet_fields": [], "array_paths": {},
                "preview": rows[:5], "record_count": len(rows), "suggested_mapping": mapping, "notes": []}
    leaves: list[str] = []
    arrays: dict = {}
    for rec in source.records[:20]:
        l, a = _leaf_paths(rec)
        leaves += [x for x in l if x not in leaves]
        for k, v in a.items():
            arrays[k] = list(dict.fromkeys(arrays.get(k, []) + v))
    mapping = {"fields": _suggest(leaves, tkeys, synonyms=_TASK_SYNONYMS)}
    return {"format": "json", "sheets": {}, "fields": leaves, "bill_sheet_fields": [], "array_paths": arrays,
            "preview": source.records[:5], "record_count": len(source.records), "suggested_mapping": mapping, "notes": []}


# --------------------------------------------------------------- mapping ---

def _clean_date(v: Any, fmt: Optional[str]) -> Any:
    if isinstance(v, (date, datetime)) or v in (None, ""):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 10**9:  # epoch seconds / ms
        return datetime.utcfromtimestamp(v / 1000 if v > 10**11 else v).date()
    if fmt:
        try:
            return datetime.strptime(str(v).strip(), fmt).date()
        except ValueError:
            return v  # the importer reports it
    s = str(v).strip()
    return s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}[T ]", s) else v


def build_records(source: SourceData, mapping: dict) -> tuple[list[dict], list[str]]:
    """Applies the mapping -> (canonical project records, notes)."""
    fmap = mapping.get("fields") or {}
    bmap = mapping.get("bill_fields") or {}
    defaults = mapping.get("defaults") or {}
    status_map = {str(k).strip().lower(): str(v).strip().lower() for k, v in (mapping.get("status_map") or {}).items() if k}
    date_fmt = (mapping.get("date_format") or "").strip() or None
    if not fmap.get("name"):
        raise AppError("Map the 'Project name' field first.", code="BAD_MAPPING")

    def project_from(row: dict, n: int) -> dict:
        rec = {"row": n}
        for key, _label, _req, _hint in PROJECT_FIELDS:
            src = fmap.get(key)
            val = get_path(row, src) if src else None
            if val in (None, "") and defaults.get(key) not in (None, ""):
                val = defaults[key]
            rec[key] = val
        if rec.get("status") not in (None, ""):
            low = str(rec["status"]).strip().lower()
            rec["status"] = status_map.get(low, low)
        rec["start_date"] = _clean_date(rec.get("start_date"), date_fmt)
        rec["end_date"] = _clean_date(rec.get("end_date"), date_fmt)
        rec["bill_codes"] = []
        return rec

    def bill_from(row: dict, n: int) -> Optional[dict]:
        b = {"row": n}
        for key, *_ in BILL_FIELDS:
            src = bmap.get(key)
            b[key] = get_path(row, src) if src else None
        return b if str(b.get("bill_code") or "").strip() else None

    notes: list[str] = []
    records: dict[str, dict] = {}
    order: list[str] = []

    def add(row: dict, n: int) -> Optional[dict]:
        name = str(get_path(row, fmap["name"]) or "").strip()
        if not name:
            records[f"__blank{n}"] = project_from(row, n)
            order.append(f"__blank{n}")
            return None
        key = name.lower()
        if key not in records:
            records[key] = project_from(row, n)
            order.append(key)
        return records[key]

    if source.kind == "tabular":
        sheet = mapping.get("sheet") if mapping.get("sheet") in source.tables else next(iter(source.tables), None)
        if sheet is None:
            raise AppError("No data found in that source.", code="BAD_FILE")
        rows = source.tables[sheet]
        flat_bills = not mapping.get("bill_sheet")
        for i, row in enumerate(rows):
            rec = add(row, i + 2)
            if rec is not None and flat_bills and bmap.get("bill_code"):
                b = bill_from(row, i + 2)
                if b:
                    rec["bill_codes"].append(b)
        if mapping.get("bill_sheet") and mapping["bill_sheet"] in source.tables:
            key_col = mapping.get("bill_project_key")
            if not key_col:
                notes.append("Bill codes sheet has no 'project name' column mapped, so its rows were ignored.")
            else:
                for i, row in enumerate(source.tables[mapping["bill_sheet"]]):
                    pname = str(get_path(row, key_col) or "").strip().lower()
                    b = bill_from(row, i + 2)
                    if not b:
                        continue
                    if pname in records:
                        records[pname]["bill_codes"].append(b)
                    else:
                        notes.append(f"Bill code row {i + 2}: project '{pname or '(blank)'}' isn't in the project data, so it was ignored.")
    else:
        path = (mapping.get("bill_codes_path") or "").strip()
        for i, row in enumerate(source.records):
            rec = add(row, i + 1)
            if rec is None:
                continue
            if path:
                items = get_path(row, path)
                if isinstance(items, dict):
                    items = [items]
                for j, item in enumerate(items if isinstance(items, list) else []):
                    if isinstance(item, dict):
                        b = bill_from(item, j + 1)
                        if b:
                            rec["bill_codes"].append(b)
            elif bmap.get("bill_code"):
                b = bill_from(row, i + 1)
                if b:
                    rec["bill_codes"].append(b)

    out = [records[k] for k in order]
    if len(out) > MAX_PROJECTS:
        raise AppError(f"Too many projects — {MAX_PROJECTS} max per run.", code="TOO_MANY_ROWS")
    if sum(len(r["bill_codes"]) for r in out) > MAX_BILL_ROWS:
        raise AppError(f"Too many bill-code rows — {MAX_BILL_ROWS} max per run.", code="TOO_MANY_ROWS")
    if not out:
        raise AppError("The source has no project rows.", code="BAD_FILE")
    return out, notes


def build_task_records(source: SourceData, mapping: dict) -> tuple[list[dict], list[str]]:
    """Applies the mapping -> (canonical task records, notes)."""
    fmap = mapping.get("fields") or {}
    defaults = mapping.get("defaults") or {}
    status_map = {str(k).strip().lower(): str(v).strip().lower() for k, v in (mapping.get("status_map") or {}).items() if k}
    date_fmt = (mapping.get("date_format") or "").strip() or None
    if not fmap.get("name"):
        raise AppError("Map the 'Task name' field first.", code="BAD_MAPPING")
    if not fmap.get("project") and not defaults.get("project"):
        raise AppError("Map the 'Project' field, or set a default project.", code="BAD_MAPPING")

    if source.kind == "tabular":
        sheet = mapping.get("sheet") if mapping.get("sheet") in source.tables else next(iter(source.tables), None)
        if sheet is None:
            raise AppError("No data found in that source.", code="BAD_FILE")
        rows, first = source.tables[sheet], 2  # row 1 is the header
    else:
        rows, first = source.records, 1

    out: list[dict] = []
    for i, row in enumerate(rows):
        rec: dict = {"row": i + first}
        for key, *_ in TASK_FIELDS:
            path = fmap.get(key)
            val = get_path(row, path) if path else None
            if val in (None, "") and defaults.get(key) not in (None, ""):
                val = defaults[key]
            rec[key] = val
        if rec.get("status") not in (None, ""):
            low = str(rec["status"]).strip().lower()
            rec["status"] = status_map.get(low, rec["status"])
        rec["start_date"] = _clean_date(rec.get("start_date"), date_fmt)
        rec["due_date"] = _clean_date(rec.get("due_date"), date_fmt)
        if all(rec.get(k) in (None, "") for k in ("name", "project")):
            continue  # an empty row
        out.append(rec)
    if len(out) > MAX_TASKS:
        raise AppError(f"Too many tasks — {MAX_TASKS} max per run.", code="TOO_MANY_ROWS")
    if not out:
        raise AppError("The source has no task rows.", code="BAD_FILE")
    return out, []

"""Setup assistant: a chat that walks an Admin / Manager through setting up a project, one thing at a time.

Order: project -> project positions -> bill codes & rates (per position) -> approval hierarchy -> people & assignments.

How it works
  * The conversation state lives in the browser and comes back with every turn (`state`). This module holds no data.
  * Each turn reads the user's answer (the AI model if INSIGHTS_LLM_BASE_URL is set, else simple rules; the model is
    only used when the rules can't read the answer), updates the draft, and asks the next question.
  * When one thing is fully described it returns a *proposal*: the exact API request that would create it. The browser
    shows it, the user clicks Create, the browser runs the request as the signed-in user (so every permission,
    organization and licence check of the normal screens applies) and reports back with an `event`.
  * Admins may create positions, bill codes and employees; managers can only pick existing ones.
"""
import json
import logging
import re
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import Any, Optional

from app.db.database import Database
from app.dependencies import is_admin
from app.gateway.errors import ForbiddenError, NotFoundError
from app.repositories import project_repo
from app.services import org_scope
from app.models.setup_assistant import SetupProposal, SetupTurnIn, SetupTurnOut
from app.services import insights_llm

log = logging.getLogger("tsheet.setup_assistant")

MAX_STATE_BYTES = 40_000
SKIP_WORDS = {"skip", "none", "no", "nope", "n/a", "na", "nothing", "-", "no client", "not needed", "later"}
YES_WORDS = {"yes", "y", "yep", "yeah", "ok", "okay", "create", "create it", "confirm", "go ahead", "do it", "sure", "approve"}
DONE_WORDS = {"done", "no more", "that's all", "thats all", "that is all", "finish", "finished", "no one else", "nobody else", "all done", "nope", "no"}
RETRY_WORDS = {"retry", "try again", "again"}
RESTART_WORDS = {"start over", "restart", "reset", "start again"}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def require_project_owner(db: Database, user: dict, project_id: str) -> dict:
    """The project's own manager, or an admin of its organization. Anyone else (including a manager of another project) is refused."""
    project = project_repo.get_by_id(db, project_id)
    if not project:
        raise NotFoundError("Project not found.")
    org_scope.ensure_project(user, project)
    if not is_admin(user) and project.get("manager_id") != user["id"]:
        raise ForbiddenError("You can only set up projects you manage.")
    return project


# ------------------------------------- small parsers -------------------------------------

def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9@.\- ]+", " ", str(s or "").lower())).strip()


def _words(msg: str) -> str:
    return _norm(msg).strip(" .!")


def find_dates(text: str, today: date) -> list[date]:
    """Every date written in the text, in order. Day-first (28-02-2027, 28/02/2027, 28 Feb 2027), ISO, or 'Feb 28, 2027'."""
    found: list[tuple[int, date]] = []
    t = text.lower()

    def add(pos: int, y: int, m: int, d: int):
        try:
            found.append((pos, date(y, m, d)))
        except ValueError:
            pass

    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t):
        add(m.start(), int(m[1]), int(m[2]), int(m[3])); spans.append(m.span())
    for m in re.finditer(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", t):
        if not any(a <= m.start() < b for a, b in spans):
            add(m.start(), int(m[3]), int(m[2]), int(m[1])); spans.append(m.span())
    mon = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{mon}\.?,?(?:\s+(\d{{4}}))?", t):
        if not any(a <= m.start() < b for a, b in spans):
            add(m.start(), int(m[3]) if m[3] else today.year, MONTHS[m[2][:3]], int(m[1])); spans.append(m.span())
    for m in re.finditer(rf"\b{mon}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?(?:\s+(\d{{4}}))?", t):
        if not any(a <= m.start() < b for a, b in spans):
            add(m.start(), int(m[3]) if m[3] else today.year, MONTHS[m[1][:3]], int(m[2])); spans.append(m.span())
    for word, delta in (("today", 0), ("tomorrow", 1)):
        for m in re.finditer(rf"\b{word}\b", t):
            found.append((m.start(), today + timedelta(days=delta)))
    found.sort(key=lambda x: x[0])
    return [d for _p, d in found]


def find_number(text: str) -> Optional[float]:
    m = re.search(r"(?<![\w.-])(\d+(?:[.,]\d+)?)(?![\w-])", text.replace(",", "") if re.search(r"\d,\d{3}", text) else text)
    return float(m[1].replace(",", ".")) if m else None


def split_list(text: str) -> list[str]:
    parts = re.split(r",|;|\n|\band\b|&|\+", text, flags=re.I)
    return [p.strip(" .'\"") for p in parts if p.strip(" .'\"")]


def best_match(name: str, items: list[dict], keys: tuple[str, ...]) -> tuple[Optional[dict], list[dict]]:
    """(match, close candidates). A match is exact, a prefix/contained word, or a very close spelling; several
    plausible people give no match but a candidate list so the assistant can ask which one."""
    n = _norm(name)
    if not n:
        return None, []
    scored: list[tuple[float, dict]] = []
    for it in items:
        best = 0.0
        for k in keys:
            v = _norm(it.get(k))
            if not v:
                continue
            if v == n:
                best = max(best, 1.0)
            elif v.startswith(n) or n.startswith(v) or f" {n} " in f" {v} ":
                best = max(best, 0.9)
            else:
                best = max(best, SequenceMatcher(None, n, v).ratio() * 0.85)
        if best >= 0.7:
            scored.append((best, it))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return None, []
    top = [it for s, it in scored if s >= scored[0][0] - 0.001]
    if scored[0][0] >= 0.99 and len(top) == 1:
        return top[0], []
    if len(top) == 1 and scored[0][0] >= 0.85:
        return top[0], []
    return None, [it for _s, it in scored[:5]]


def _cap(s: str, n: int) -> str:
    return s.strip()[:n]


# ------------------------------------- the AI model (optional) -------------------------------------

_SCHEMAS = {
    "project": '{"name": string|null, "client_name": string|null, "start_date": "YYYY-MM-DD"|null, "end_date": "YYYY-MM-DD"|null, "bill_hours": number|null}',
    "positions": '{"positions": [string]}',
    "bill_codes": '{"bill_code": string|null, "rate": number|null, "overtime_percent": number|null}',
    "approvers": '{"levels": [[string]]}  (each inner list = the names at one level, Level 1 first; [] if the user wants the reporting manager)',
    "assignments": '{"people": [string], "position": string|null, "start_date": "YYYY-MM-DD"|null, "end_date": "YYYY-MM-DD"|null, "whole_project": boolean, "email": string|null}',
}


def _ask_model(step: str, message: str, today: date, hint: str = "") -> Optional[dict]:
    """The model reads the user's sentence into the step's fields. Any trouble -> None (the rules take over)."""
    if step not in _SCHEMAS or not insights_llm.configured():
        return None
    system = (
        "You read a user's message while they set up a timesheet project and pull out the fields they gave. "
        f"Today is {today.isoformat()}. Reply with ONE JSON object of exactly this shape, using null / [] for anything not stated, "
        f"never guessing: {_SCHEMAS[step]}. Dates must be ISO (YYYY-MM-DD); dates written like 28-02-2027 are day-month-year. {hint}"
    )
    try:
        out = insights_llm.call_model([{"role": "system", "content": system}, {"role": "user", "content": message}])
    except insights_llm.LlmUnavailable as e:
        log.info("setup assistant: model unavailable (%s)", e)
        return None
    except Exception:  # never let a model problem break the chat
        log.exception("setup assistant: model failed")
        return None
    return out if isinstance(out, dict) else None


def _iso(v: Any) -> Optional[date]:
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def _num(v: Any) -> Optional[float]:
    try:
        return float(v) if v is not None and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


# ------------------------------------- state helpers -------------------------------------

def new_state() -> dict:
    return {"step": "project", "asked": None, "draft": {}, "project": None, "positions": [], "pos_queue": [], "lines": [],
            "bc_i": 0, "extra_codes": [], "approvers_done": False, "queue": [], "people": [], "assigned": [], "pending": None,
            "created": [], "assigned_info": [], "task": {}}


def _clean_state(state: Optional[dict]) -> dict:
    base = new_state()
    if not isinstance(state, dict) or len(json.dumps(state, default=str)) > MAX_STATE_BYTES:
        return base
    for k, default in base.items():
        if k in state and (k in ("project", "pending", "asked") or type(state[k]) is type(default)):
            base[k] = state[k]
    if base["step"] not in ("project", "positions", "bill_codes", "approvers", "assignments", "done"):
        base["step"] = "project"
    return base


class _Ctx:
    def __init__(self, inp: SetupTurnIn, actor: dict, today: date):
        c = inp.context
        self.is_admin = actor.get("role") == "admin"
        self.me = {"id": actor.get("id"), "name": actor.get("full_name", "you")}
        self.all_projects = c.projects
        # A manager can only set up projects they manage; an admin any project of their organization (the server re-checks).
        self.projects = c.projects if self.is_admin else [p for p in c.projects if p.get("manager_id") == self.me["id"]]
        self.users, self.orgs = c.users, c.organizations
        self.positions_all, self.codes_all = c.positions, c.bill_codes
        self.is_superuser = bool(actor.get("is_superuser")) and self.is_admin
        self.today = today

    def managers(self):
        return [u for u in self.users if u.get("role") == "manager"]

    def people(self):
        return [u for u in self.users if u.get("role") in ("employee", "manager")]


def _out(st: dict, reply: str, *, proposal: Optional[dict] = None, quick: Optional[list[str]] = None, engine: str = "rules",
         finished: bool = False, execute: bool = False, keep_pending: bool = False) -> SetupTurnOut:
    if not keep_pending:
        st["pending"] = proposal
    return SetupTurnOut(reply=reply, state=st, proposal=SetupProposal(**proposal) if proposal else None,
                        quick_replies=(quick or [])[:8], engine=engine, finished=finished, execute=execute)


def _f(key: str, label: str, value: Any, kind: str = "text", *, required: bool = False, target: str = "body", options: Optional[list] = None) -> dict:
    """One editable input on a proposal card. `target` says where the value goes in the request: the body, or the last bill-code line."""
    out = {"key": key, "label": label, "type": kind, "value": "" if value is None else value, "required": required, "target": target}
    if options:
        out["options"] = options
    return out


def _fmt(d: Optional[str]) -> str:
    try:
        return date.fromisoformat(d).strftime("%d-%m-%Y") if d else "—"
    except ValueError:
        return d or "—"


# ------------------------------------- step: project -------------------------------------

_PROJECT_ORDER = ["name", "client_name", "start_date", "end_date", "bill_hours", "manager", "organization"]


def _project_slots(ctx: _Ctx) -> list[str]:
    return [s for s in _PROJECT_ORDER if not (s == "manager" and not ctx.is_admin) and not (s == "organization" and not ctx.is_superuser)]


def _project_question(slot: str, ctx: _Ctx) -> tuple[str, list[str]]:
    return {
        "name": ("What should the project be called?", []),
        "client_name": ("Who is the client? (or say skip)", ["skip"]),
        "start_date": ("When does the project start? e.g. 01-01-2027 (or skip)", ["skip"]),
        "end_date": ("And when does it end? (or skip)", ["skip"]),
        "bill_hours": ("How many billable hours per day? The usual is 8.", ["8", "9"]),
        "manager": (f"Who manages the project? Say a name, or 'me' to manage it yourself.", ["me"] + [u["full_name"] for u in ctx.managers()[:5]]),
        "organization": ("Which organization is it for?", [o["name"] for o in ctx.orgs[:6]]),
    }[slot]


def _project_apply(slot: str, msg: str, ctx: _Ctx, d: dict) -> Optional[str]:
    """Reads the answer to one slot into the draft. Returns an error text to show when it couldn't be read."""
    w = _words(msg)
    skipped = w in SKIP_WORDS
    if slot == "name":
        name = re.sub(r"^(?:please\s+)?(?:create|add|set ?up|make|new)\s+(?:a\s+|the\s+)?(?:new\s+)?project\s*(?:called|named|:)?\s*", "", msg.strip(), flags=re.I)
        name = re.sub(r"^(?:it'?s|its|call it|name is|called|named)\s+", "", name, flags=re.I).strip(" .\"'")
        if not name or skipped:
            return "I need a name for the project."
        d["name"] = _cap(name, 120)
    elif slot == "client_name":
        d["client_name"] = "" if skipped else _cap(msg.strip(" .\"'"), 120)
    elif slot in ("start_date", "end_date"):
        if skipped:
            d[slot] = ""
        else:
            dates = find_dates(msg, ctx.today)
            if not dates:
                return "I couldn't read that date. Please write it like 28-02-2027."
            d[slot] = dates[0].isoformat()
    elif slot == "bill_hours":
        n = 8.0 if (skipped or w in ("default", "usual", "standard")) else find_number(msg)
        if n is None or not (0 < n <= 24):
            return "Please give hours per day between 1 and 24, e.g. 8."
        d["bill_hours"] = n
    elif slot == "manager":
        if skipped or w in ("me", "myself", "i will", "i"):
            d["manager_id"], d["manager_name"] = "", ""
        else:
            m, cands = best_match(msg, ctx.managers(), ("full_name", "email"))
            if not m:
                names = ", ".join(c["full_name"] for c in (cands or ctx.managers())[:5]) or "no managers found"
                return f"I couldn't match that to a manager. Options: {names}."
            d["manager_id"], d["manager_name"] = m["id"], m["full_name"]
    elif slot == "organization":
        m, cands = best_match(msg, ctx.orgs, ("name",))
        if not m:
            return "I couldn't match that organization. Options: " + ", ".join(o["name"] for o in (cands or ctx.orgs)[:6])
        d["organization_id"], d["organization_name"] = m["id"], m["name"]
    return None


def _project_multi(msg: str, ctx: _Ctx, d: dict, engine_box: list) -> None:
    """A first message can carry several details ("Apollo for Acme from 1 Jan to 30 Jun 2027")."""
    ai = _ask_model("project", msg, ctx.today)
    if ai:
        engine_box.append("ai")
        if isinstance(ai.get("name"), str) and ai["name"].strip():
            d["name"] = _cap(ai["name"], 120)
        if isinstance(ai.get("client_name"), str) and ai["client_name"].strip():
            d["client_name"] = _cap(ai["client_name"], 120)
        for k in ("start_date", "end_date"):
            if _iso(ai.get(k)):
                d[k] = ai[k][:10]
        n = _num(ai.get("bill_hours"))
        if n and 0 < n <= 24:
            d["bill_hours"] = n
        if "name" in d:
            return
    dates = find_dates(msg, ctx.today)
    if len(dates) >= 2:
        d["start_date"], d["end_date"] = dates[0].isoformat(), dates[1].isoformat()
    elif len(dates) == 1:
        d["end_date" if re.search(r"\b(until|till|ends?|ending|to|by)\b", msg, re.I) and not re.search(r"\b(from|start|starting|begin)", msg, re.I) else "start_date"] = dates[0].isoformat()
    stop = r"(?=\s+(?:from|starting|start|between|until|till|with|to)\b|,|;|\s\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|\s\d{4}-\d{2}-\d{2}|$)"
    m = re.search(r"\b(?:for|client)\s+(?:client\s+)?(.+?)" + stop, msg, re.I)
    if m and "client_name" not in d and m[1].strip():
        d["client_name"] = _cap(m[1].strip(" .\"'"), 120)
    text = re.sub(r"^(?:please\s+)?(?:create|add|set ?up|make|new)\s+(?:a\s+|the\s+)?(?:new\s+)?project\s*(?:called|named|:)?\s*", "", msg.strip(), flags=re.I)
    cut = re.search(r"\s+(?:for|from|starting|start|between|client|with|until|till|by)\b|,|;|\s\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|\s\d{4}-\d{2}-\d{2}", text, re.I)
    name = (text[: cut.start()] if cut else text).strip(" .\"'")
    if name and "name" not in d:
        d["name"] = _cap(name, 120)


def _project_proposal(d: dict, ctx: _Ctx) -> dict:
    body: dict[str, Any] = {"name": d["name"], "status": "active", "bill_hours": d.get("bill_hours", 8)}
    for k in ("client_name", "start_date", "end_date"):
        if d.get(k):
            body[k] = d[k]
    if d.get("manager_id"):
        body["manager_id"] = d["manager_id"]
    if d.get("organization_id"):
        body["organization_id"] = d["organization_id"]
    rows = []
    if ctx.is_admin:
        rows.append(["Manager", d.get("manager_name") or ctx.me["name"]])
    if d.get("organization_name"):
        rows.append(["Organization", d["organization_name"]])
    fields = [_f("name", "Name", d["name"], required=True), _f("client_name", "Client", d.get("client_name") or ""),
              _f("start_date", "Start date", d.get("start_date") or "", "date"), _f("end_date", "End date", d.get("end_date") or "", "date"),
              _f("bill_hours", "Billable hours / day", d.get("bill_hours", 8), "number", required=True)]
    return {"kind": "project", "title": "Create this project?", "summary": rows, "fields": fields, "request": {"method": "POST", "path": "/projects", "body": body}}


def _project_correct(msg: str, ctx: _Ctx, d: dict) -> bool:
    """After the summary: 'make the end date 30-07-2027', 'client is Acme', 'hours 9', 'rename to Apollo 2'."""
    low, dates, hit = msg.lower(), find_dates(msg, ctx.today), False
    if dates and re.search(r"\bend|finish|until|to\b", low) and not re.search(r"\bstart|begin", low):
        d["end_date"], hit = dates[-1].isoformat(), True
    elif dates and re.search(r"\bstart|begin|from\b", low):
        d["start_date"], hit = dates[0].isoformat(), True
    m = re.search(r"\bclient\s*(?:is|to|:)?\s*(.+)$", msg, re.I)
    if m:
        d["client_name"], hit = _cap(m[1].strip(" .\"'"), 120), True
    m = re.search(r"\b(?:hours?|bill hours)\D{0,12}(\d+(?:\.\d+)?)", msg, re.I)
    if m and 0 < float(m[1]) <= 24:
        d["bill_hours"], hit = float(m[1]), True
    m = re.search(r"\b(?:rename|name|call it|called)\s*(?:it|to|is|:)?\s*(.+)$", msg, re.I)
    if m and m[1].strip():
        d["name"], hit = _cap(m[1].strip(" .\"'"), 120), True
    return hit


def _step_project(st: dict, msg: str, ctx: _Ctx) -> SetupTurnOut:
    d, box = st["draft"], []
    slots = _project_slots(ctx)
    asked, err = st.get("asked"), None
    key = {"manager": "manager_id", "organization": "organization_id"}
    answered = lambda s_: key.get(s_, s_) in d
    if asked is None and "name" in d:                     # fixing something in the summary
        if not _project_correct(msg, ctx, d):
            err = "Tell me what to change, e.g. “end date 30-07-2027” or “client is Acme”, or say “create”."
    elif asked is None or (asked == "name" and len(msg) > 40):  # first message: may carry several details
        _project_multi(msg, ctx, d, box)
        if "name" not in d:
            err = _project_apply("name", msg, ctx, d)
    elif asked in slots:
        err = _project_apply(asked, msg, ctx, d)
    engine = "ai" if box else "rules"
    if err:
        return _out(st, err, quick=_project_question(asked, ctx)[1] if asked in slots else [], engine=engine)
    if d.get("name"):  # an existing project with that name: carry on setting that one up instead of creating a duplicate
        existing = next((p for p in ctx.projects if _norm(p.get("name")) == _norm(d["name"])), None)
        if not existing and any(_norm(p.get("name")) == _norm(d["name"]) for p in ctx.all_projects):
            d.pop("name", None)
            st["asked"] = "name"
            return _out(st, "There's already a project with that name that you don't manage, and only its own manager (or an admin) can set it up. Pick another name.", engine=engine)
        if existing:
            st["project"] = {"id": existing["id"], "name": existing["name"], "start_date": existing.get("start_date"), "end_date": existing.get("end_date"), "project_code": existing.get("project_code"),
                             "organization_name": existing.get("organization_name") or ctx_org_name(ctx, existing.get("organization_id"))}
            st["step"], st["asked"], st["draft"] = "positions", None, {}
            return _out(st, f"A project called “{existing['name']}” already exists, so I'll set that one up rather than create a duplicate.\n\n" + _positions_question(ctx),
                        quick=_position_quick(ctx), engine=engine)
    if d.get("start_date") and d.get("end_date") and d["end_date"] < d["start_date"]:
        d.pop("end_date")
        st["asked"] = "end_date"
        return _out(st, "The end date is before the start date. When does it end?", engine=engine)
    missing = next((s_ for s_ in slots if not answered(s_)), None)
    if missing:
        st["asked"] = missing
        q, quick = _project_question(missing, ctx)
        got = [f"{k}: {v}" for k, v in (("name", d.get("name")), ("client", d.get("client_name")),
                                          ("start", _fmt(d["start_date"]) if d.get("start_date") else None),
                                          ("end", _fmt(d["end_date"]) if d.get("end_date") else None)) if v]
        pre = ("Got it (" + "; ".join(got) + ").\n\n") if got and asked is None else ""
        return _out(st, pre + q, quick=quick, engine=engine)
    st["asked"] = None
    return _out(st, "Here's the project. Create it?", proposal=_project_proposal(d, ctx), quick=["Create", "Change something"], engine=engine)


# ------------------------------------- step: positions -------------------------------------

def _all_positions(ctx: _Ctx, st: dict) -> list[dict]:
    seen = {p["id"] for p in ctx.positions_all}
    return list(ctx.positions_all) + [p for p in st["positions"] if p["id"] not in seen]


def _position_quick(ctx: _Ctx) -> list[str]:
    return [p["name"] for p in ctx.positions_all[:6]]


def _positions_question(ctx: _Ctx) -> str:
    have = ", ".join(p["name"] for p in ctx.positions_all[:12])
    q = "Which project positions will people hold on this project? List them, e.g. “Developer, Tester, Project Lead”."
    if have:
        q += f"\nExisting positions: {have}."
    return q


def ctx_org_name(ctx: "_Ctx", org_id: Optional[str]) -> Optional[str]:
    return next((o["name"] for o in ctx.orgs if o.get("id") == org_id), None) if org_id else None


def _project_lines(st: dict) -> list:
    """Organization and project the new records are mapped to (always the confirmed project's organization)."""
    p = st["project"]
    return ([["Organization", p["organization_name"]]] if p.get("organization_name") else []) + [["Project", p["name"]]]


def _position_proposal(st: dict, name: str) -> dict:
    return {"kind": "position", "title": "Create this project position?", "summary": _project_lines(st),
            "fields": [_f("name", "Position name", name, required=True), _f("description", "Description", "")],
            "request": {"method": "POST", "path": f"/setup-assistant/projects/{st['project']['id']}/positions", "body": {"name": name, "base_role": "employee", "description": None}}}


def _step_positions(st: dict, msg: str, ctx: _Ctx) -> SetupTurnOut:
    w = _words(msg)
    if st["pos_queue"] and w in YES_WORDS | {"create"}:
        pass  # handled by the caller (execute)
    if st["positions"] and (w in DONE_WORDS or w in ("next", "continue", "carry on", "go on", "proceed", "keep them", "no change", "no changes")):
        return _next_position_or_on(st, ctx)  # keep the positions as they are and carry on
    names: list[str] = []
    engine = "rules"
    ai = _ask_model("positions", msg, ctx.today)
    if ai and isinstance(ai.get("positions"), list):
        names = [str(x).strip() for x in ai["positions"] if str(x).strip()]
        engine = "ai" if names else "rules"
    if not names:
        text = re.sub(r"^(?:please\s+)?(?:(?:create|add|make|new)\s+)*(?:the\s+)?(?:new\s+)?(?:project\s+)?(?:positions?|roles?)\s*(?:called|named|are|is|will be|:|-)?\s*", "", msg.strip(), flags=re.I)
        names = split_list(text)
    names = [_cap(re.sub(r"^(?:a|an|the)\s+", "", n, flags=re.I), 100) for n in names][:12]
    if not names:
        return _out(st, _positions_question(ctx), quick=_position_quick(ctx))
    allp = _all_positions(ctx, st)
    resolved, to_create, unknown = [], [], []
    for n in names:
        m, cands = best_match(n, allp, ("name",))
        if m:
            if m["id"] not in [r["id"] for r in resolved]:
                resolved.append({"id": m["id"], "name": m["name"]})
        elif _norm(n) not in [_norm(x) for x in to_create]:
            to_create.append(n)
    if unknown:
        return _out(st, "These positions don't exist yet: " + ", ".join(unknown) + ". Only an admin can add positions, so please pick from the existing ones"
                    + (": " + ", ".join(p["name"] for p in allp[:12]) if allp else " (there are none yet; ask an admin to add them)") + ".",
                    quick=_position_quick(ctx), engine=engine)
    st["positions"] = [p for p in st["positions"] if p["id"] in {r["id"] for r in resolved}] or []
    for r in resolved:
        if r["id"] not in [p["id"] for p in st["positions"]]:
            st["positions"].append(r)
    st["pos_queue"] = to_create
    return _next_position_or_on(st, ctx, engine)


def _next_position_or_on(st: dict, ctx: _Ctx, engine: str = "rules", prefix: str = "") -> SetupTurnOut:
    if st["pos_queue"]:
        n = st["pos_queue"][0]
        left = len(st["pos_queue"])
        return _out(st, f"{prefix}“{n}” isn't an existing position. Shall I create it?" + (f" ({left - 1} more to add after this.)" if left > 1 else ""),
                    proposal=_position_proposal(st, n), quick=["Create", "Skip this one"], engine=engine)
    if not st["positions"]:
        return _out(st, prefix + "I need at least one position to continue. " + _positions_question(ctx), quick=_position_quick(ctx), engine=engine)
    st["step"], st["bc_i"], st["draft"], st["asked"] = "bill_codes", _first_open_pos(st), {}, None
    return _bill_question(st, ctx, prefix=prefix + "Positions: " + ", ".join(p["name"] for p in st["positions"]) + ".\n\n", engine=engine)


# ------------------------------------- step: bill codes -------------------------------------

def _codes_free(ctx: _Ctx, st: dict) -> list[dict]:
    used = {l["bill_code_id"] for l in st["lines"]}
    allc = list(ctx.codes_all) + [c for c in st["extra_codes"] if c["id"] not in {x["id"] for x in ctx.codes_all}]
    return [c for c in allc if c["id"] not in used]


def _full_code(st: dict, code: str) -> str:
    """Bill codes are saved as BC-<project code>-<suffix> (as on the Bill Codes page)."""
    pc = (st.get("project") or {}).get("project_code")
    code = code.strip()
    return code if (not pc or code.upper().startswith("BC-")) else f"BC-{pc}-{code}"


def _bill_question(st: dict, ctx: _Ctx, prefix: str = "", engine: str = "rules") -> SetupTurnOut:
    pos = st["positions"][st["bc_i"]] if st["bc_i"] < len(st["positions"]) else None
    if not pos:
        return _go_approvers(st, ctx, prefix=prefix, engine=engine)
    free = _codes_free(ctx, st)
    q = f"{prefix}Which bill code and hourly rate for **{pos['name']}**? e.g. “{free[0]['code'] if free else 'BC-001'} at 100”."
    if free:
        q += "\nAvailable codes: " + ", ".join(c["code"] for c in free[:10]) + (" …" if len(free) > 10 else "") + "."
    else:
        q += "\nThere are no unassigned bill codes, so type a new code and I'll offer to create it."
    st["asked"] = "bill_code"
    return _out(st, q, quick=[c["code"] for c in free[:6]] + ["skip"], engine=engine)


def _code_from_text(msg: str, free: list[dict]) -> tuple[Optional[dict], str]:
    """Finds a known bill code in the text; returns (code, text with the code removed)."""
    low = msg.lower()
    for c in sorted(free, key=lambda c: -len(c["code"])):
        i = low.find(str(c["code"]).lower())
        if i >= 0:
            return c, (msg[:i] + " " + msg[i + len(str(c["code"])):])
    # The short form people type ("PL01") for a full code like BC-PRJ-ABC-0002-PL01, when only one code ends that way.
    for t in re.findall(r"[A-Za-z0-9._]+", msg):
        hits = [c for c in free if str(c["code"]).lower().endswith("-" + t.lower())]
        if len(hits) == 1 and len(t) >= 2 and not t.isdigit():
            return hits[0], msg.replace(t, " ", 1)
    return None, msg


def _rate_and_overtime(text: str) -> tuple[Optional[float], Optional[float]]:
    """'at 100 overtime 150%' -> (100, 150). Overtime is a percent of the rate; '1.5x' means 150."""
    ot = re.search(r"(?:overtime|ot)\D{0,12}(\d+(?:\.\d+)?)\s*(%|x)?", text, re.I)
    main = re.sub(r"(?:overtime|ot)\D{0,12}\d+(?:\.\d+)?\s*(?:%|x)?", " ", text, flags=re.I)
    pct = None
    if ot:
        v = float(ot[1])
        pct = v * 100 if (ot[2] == "x" or v < 5) else v
    return find_number(main), pct


def _labelled(msg: str) -> dict:
    """'Code - AI001 and Description - AI Lead I, Bill Rate: 1000' -> {code, description, rate}."""
    out: dict[str, Any] = {}
    m = re.search(r"\b(?:bill\s*)?code\s*[-:=]\s*([A-Za-z0-9][\w.\-]*)", msg, re.I)
    if m:
        out["code"] = m[1]
    m = re.search(r"\bdescription\s*[-:=]\s*(.+?)(?=\s*(?:,|;|\band\b\s+(?:bill\s*)?(?:rate|code|overtime)|\b(?:bill\s*)?rate\b|\bovertime\b)|$)", msg, re.I)
    if m and m[1].strip():
        out["description"] = _cap(m[1].strip(" .\"'"), 200)
    m = re.search(r"\b(?:bill\s*)?rate\s*[-:=]?\s*(\d+(?:\.\d+)?)", msg, re.I)
    if m:
        out["rate"] = float(m[1])
    return out


def _looks_like_code(tok: str) -> bool:
    return bool(re.search(r"[-_\d]", tok)) or (tok.isupper() and len(tok) >= 3)


def _step_bill_codes(st: dict, msg: str, ctx: _Ctx) -> SetupTurnOut:
    d, engine = st["draft"], "rules"
    w = _words(msg)
    pos = st["positions"][st["bc_i"]] if st["bc_i"] < len(st["positions"]) else None
    if not pos:
        return _go_approvers(st, ctx)
    if w.startswith("skip") or (w in SKIP_WORDS and st.get("asked") not in ("overtime", "rate")):
        st["bc_i"] += 1
        st["draft"], st["asked"] = {}, None
        return _bill_question(st, ctx, prefix=f"Okay, no bill code for {pos['name']}.\n\n")
    free = _codes_free(ctx, st)
    asked = st.get("asked")
    if re.match(r"^(?:please\s+)?(?:create|add|make|new)\b.{0,20}\bcode\b\s*$", " ".join(msg.lower().split())):
        st["asked"] = "bill_code"
        pc = (st.get("project") or {}).get("project_code")
        return _out(st, f"Okay, a new bill code for **{pos['name']}**. Give me the code" + (f" (it will be saved as BC-{pc}-<your code>)" if pc else "")
                    + ", the hourly rate and, if you like, a description. e.g. “PL02 at 100, description Project Manager”.", quick=["skip"])
    if asked == "overtime":
        d["overtime_percent"] = None if (w in SKIP_WORDS or "no" in w.split()) else find_number(msg)
        d["overtime_done"] = True
    elif asked == "rate" and "code" in d:
        n = find_number(msg)
        if n is None or n < 0:
            return _out(st, f"What hourly rate for {pos['name']}? A number, e.g. 100.")
        d["rate"] = n
    else:
        ai = _ask_model("bill_codes", msg, ctx.today, hint="rate = hourly amount; overtime_percent = overtime rate as a percent of the normal rate.")
        lab = _labelled(msg)
        code, rest = _code_from_text(msg, free)
        if not code and lab.get("code"):
            code, _c = best_match(lab["code"], free, ("code",))
        if not code and ai and isinstance(ai.get("bill_code"), str) and ai["bill_code"].strip():
            code, _c = best_match(ai["bill_code"], free, ("code",))
            engine = "ai" if code else engine
        if not code:
            code, _c = best_match(msg.strip(), free, ("code",))
        if not code:
            tok = lab.get("code") or next((t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9._\-]{2,}", msg) if _looks_like_code(t)), None)
            if tok:
                tok = _full_code(st, tok)
                d["new_code"], d["code_rest"] = tok, msg.replace(tok, " ")
                if lab.get("description"):
                    d["description"] = lab["description"]
                if "rate" in lab:
                    d["rate"] = lab["rate"]
                return _out(st, f"There's no bill code “{tok}” yet. Shall I create it?", engine=engine, quick=["Create", "Use a different code"], proposal={
                    "kind": "bill_code", "title": "Create this bill code?",
                    "summary": [["For position", pos["name"]]],
                    "fields": [_f("code", "Bill code", tok, required=True), _f("description", "Description", d.get("description") or pos["name"]),
                               _f("bill_type", "Type", "billable", "select", options=[["billable", "Billable"], ["non_billable", "Non-billable"]])],
                    "request": {"method": "POST", "path": f"/setup-assistant/projects/{st['project']['id']}/bill-codes", "body": {"code": tok, "description": d.get("description") or pos["name"], "bill_type": "billable", "is_active": True}}})
            return _out(st, "I couldn't find that bill code. " + ("Available: " + ", ".join(c["code"] for c in free[:10]) + "." if free else "There are none free; say “skip” to carry on."),
                        quick=[c["code"] for c in free[:6]] + ["skip"], engine=engine)
        d["code"] = {"id": code["id"], "code": code["code"]}
        rate, pct = _rate_and_overtime(rest)
        if "rate" in lab:
            rate = lab["rate"]
        if ai and _num(ai.get("rate")) is not None:
            rate = _num(ai["rate"])
            if _num(ai.get("overtime_percent")) is not None:
                pct = _num(ai["overtime_percent"])
            engine = "ai"
        if pct is not None:
            d["overtime_percent"], d["overtime_done"] = pct, True
        if rate is not None and rate >= 0:
            d["rate"] = rate
    if "code" in d and "rate" not in d:
        st["asked"] = "rate"
        return _out(st, f"Bill code {d['code']['code']} for {pos['name']}. What hourly rate?", engine=engine)
    if "code" in d and not d.get("overtime_done"):
        st["asked"] = "overtime"
        return _out(st, "Is overtime billed at a different rate? Give the percent of the normal rate (e.g. 150), or say “no”.", quick=["150", "no"], engine=engine)
    return _bill_proposal(st, ctx, pos, engine)


def _bill_proposal(st: dict, ctx: _Ctx, pos: dict, engine: str = "rules") -> SetupTurnOut:
    d = st["draft"]
    pct = d.get("overtime_percent")
    line = {"bill_code_id": d["code"]["id"], "bill_rate": d["rate"], "role_id": pos["id"], "overtime_enabled": bool(pct),
            "overtime_percent": pct or None}
    summary = [*_project_lines(st), ["Position", pos["name"]], ["Bill code", d["code"]["code"]]]
    fields = [_f("bill_rate", "Hourly rate", d["rate"], "number", required=True, target="last_bill_code"),
              _f("overtime_percent", "Overtime (% of rate, blank = none)", pct or "", "number", target="last_bill_code")]
    st["asked"] = None
    return _out(st, "Save this bill code on the project?", quick=["Create", "Change"], engine=engine, proposal={
        "kind": "project_bill_codes", "title": f"Add bill code for {pos['name']}?", "summary": summary, "fields": fields,
        "request": {"method": "PUT", "path": f"/projects/{st['project']['id']}/bill-codes", "body": {"bill_codes": [*st["lines"], line]}}})


# ------------------------------------- step: approvers -------------------------------------

def _go_approvers(st: dict, ctx: _Ctx, prefix: str = "", engine: str = "rules") -> SetupTurnOut:
    st["step"], st["asked"], st["draft"] = "approvers", None, {}
    names = ", ".join(u["full_name"] for u in ctx.managers()[:6])
    return _out(st, prefix + "Who approves timesheets for this project? Give names in order, Level 1 first, e.g. “Level 1: Priya; Level 2: Sam, Dee”. "
                "Anyone at a level can approve. Say “skip” if the employee's reporting manager should approve." + (f"\nManagers: {names}." if names else ""),
                quick=["skip"], engine=engine)


def _parse_levels(msg: str) -> list[list[str]]:
    # "Level 1: A Level 2: B" on one line: start a new part at every "Level N" marker.
    msg = re.sub(r"(?i)(?<!^)\s*\b(level|lvl)\s*(\d+)\s*(?=[:\-=]|\s)", lambda m: f";{m.group(1)} {m.group(2)} ", msg.strip())
    parts = [p for p in re.split(r";|\n|->|>|\bthen\b", msg, flags=re.I) if p.strip()]
    levels = []
    for p in parts:
        p = re.sub(r"^\s*(?:level|lvl|l)\s*\d+\s*[:\-=]?\s*", "", p.strip(), flags=re.I)
        p = re.sub(r"^\s*(?:\d+[.):])\s*", "", p)
        names = split_list(re.sub(r"\bor\b", ",", p, flags=re.I))
        if names:
            levels.append(names)
    return levels


def _step_approvers(st: dict, msg: str, ctx: _Ctx) -> SetupTurnOut:
    w = _words(msg)
    if w in SKIP_WORDS or w.startswith("skip") or "reporting manager" in w:
        return _go_assignments(st, ctx, prefix="Okay, the employee's reporting manager will approve.\n\n")
    engine, raw = "rules", None
    ai = _ask_model("approvers", msg, ctx.today)
    if ai and isinstance(ai.get("levels"), list):
        raw = [[str(n) for n in lv if str(n).strip()] for lv in ai["levels"] if isinstance(lv, list)]
        raw = [lv for lv in raw if lv]
        engine = "ai" if raw else "rules"
    raw = raw or _parse_levels(msg)
    if not raw:
        return _out(st, "I didn't catch any names. Try “Level 1: Priya; Level 2: Sam”, or say skip.", quick=["skip"])
    if len(raw) > 5:
        return _out(st, "A project can have at most 5 approval levels.", engine=engine)
    levels, problems, shown = [], [], []
    seen_ids = set()
    for i, names in enumerate(raw, start=1):
        ids, nm = [], []
        for n in names[:10]:
            m, cands = best_match(n, ctx.managers(), ("full_name", "email"))
            if not m:
                hint = f" (did you mean {', '.join(c['full_name'] for c in cands[:3])}?)" if cands else ""
                problems.append(f"“{n}”{hint}")
            elif m["id"] not in ids:
                ids.append(m["id"]); nm.append(m["full_name"])
        if ids:
            levels.append({"user_ids": ids}); shown.append(f"Level {len(levels)}: " + ", ".join(nm))
    if problems:
        return _out(st, "I couldn't match " + ", ".join(problems) + " to a manager in this organization. Only people with the Manager access level can approve. Try again, or say skip.",
                    quick=["skip"], engine=engine)
    return _out(st, "Set up this approval hierarchy?", quick=["Create", "Change"], engine=engine, proposal={
        "kind": "approvers", "title": "Set the approval hierarchy?", "summary": [[f"Level {i}", s.split(": ", 1)[1]] for i, s in enumerate(shown, start=1)],
        "request": {"method": "PUT", "path": f"/projects/{st['project']['id']}/approvers", "body": {"levels": levels}}})


# ------------------------------------- step: people & assignments -------------------------------------

def _go_assignments(st: dict, ctx: _Ctx, prefix: str = "", engine: str = "rules") -> SetupTurnOut:
    st["step"], st["asked"], st["draft"], st["queue"] = "assignments", None, {}, []
    return _out(st, prefix + "Now the people. Who should be assigned to this project? Give a name, or several, and I'll ask for the position and dates, "
                "e.g. “Anna and Raj as Developer, whole project”. Say “done” when there's nobody to add.", quick=["done"], engine=engine)


def _project_dates(st: dict) -> tuple[Optional[str], Optional[str]]:
    p = st.get("project") or {}
    s, e = p.get("start_date"), p.get("end_date")
    return (str(s)[:10] if s else None), (str(e)[:10] if e else None)


def _user_proposal(email: str, name: str) -> dict:
    return {"kind": "user", "title": "Add this employee?", "summary": [["Access level", "Employee"]],
            "fields": [_f("full_name", "Name", name, required=True), _f("email", "Email", email, required=True)],
            "request": {"method": "POST", "path": "/users", "body": {"email": email, "full_name": name, "role": "employee"}}}


def _assignment_proposal(st: dict, person: dict, pos: dict, start: str, end: str) -> dict:
    return {"kind": "assignment", "title": f"Assign {person['name']}?",
            "summary": [["Person", person["name"]], *_project_lines(st)],
            "fields": [_f("role_id", "Position", pos["id"], "select", required=True, options=[[p["id"], p["name"]] for p in st["positions"]]),
                       _f("start_date", "From", start, "date", required=True), _f("end_date", "To", end, "date", required=True)],
            "request": {"method": "POST", "path": "/assignments", "body": {"project_id": st["project"]["id"], "user_id": person["id"], "role_id": pos["id"], "start_date": start, "end_date": end}}}


def _step_assignments(st: dict, msg: str, ctx: _Ctx) -> SetupTurnOut:
    d, engine = st["draft"], "rules"
    w = _words(msg)
    if not st["queue"] and not d.get("people") and (w in DONE_WORDS or w.startswith("done")):
        return _finish(st, ctx)
    d.setdefault("people", [])  # resolved [{id,name}]
    d.setdefault("pending_names", [])
    sd, ed = _project_dates(st)
    asked = st.get("asked")
    ai = None
    if asked in (None, "person", "who"):
        ai = _ask_model("assignments", msg, ctx.today, hint="Names may be people or emails.")
    if ai:
        engine = "ai"
    # ---- who
    if asked in (None, "person", "who"):
        raw = [str(n) for n in (ai or {}).get("people", []) if str(n).strip()] if ai else []
        if not raw:
            # Known people named in the message first (names can contain digits: "Employee 01").
            low, taken = msg.lower(), []
            for pp in sorted(ctx.people(), key=lambda x: -len(str(x.get("full_name") or ""))):
                nm = str(pp.get("full_name") or "").strip().lower()
                i = low.find(nm) if nm else -1
                if i >= 0 and not (i + len(nm) < len(low) and low[i + len(nm)].isalnum()) and not (i and low[i - 1].isalnum()):
                    taken.append((i, pp["full_name"]))
                    low = low[:i] + " " * len(nm) + low[i + len(nm):]
            raw = [n for _i, n in sorted(taken)]
        if not raw:
            # Cut at the first date, not at any digit.
            _date = r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
            head = re.split(r"\b(?:as|in the role|position|from|for the|whole|entire|until|to)\b|\b(?:" + _date + r")", msg, maxsplit=1, flags=re.I)[0]
            head = re.sub(r"^(?:please\s+)?(?:add|assign|put)\s+", "", head.strip(), flags=re.I)
            raw = split_list(head)
        email = (ai or {}).get("email") if ai else None
        mail = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", msg)
        email = (mail[0] if mail else email) or None
        for n in raw[:10]:
            if "@" in n:
                continue
            m, cands = best_match(n, ctx.people(), ("full_name", "email"))
            if m:
                if m["id"] not in [p["id"] for p in d["people"]]:
                    d["people"].append({"id": m["id"], "name": m["full_name"]})
            elif len(cands) > 1:
                return _out(st, f"Which “{n}” do you mean? " + ", ".join(f"{c['full_name']} ({c.get('email', '')})" for c in cands[:4]), engine=engine)
            else:
                d["pending_names"].append(n)
        if mail and not raw:
            m, _c = best_match(mail[0], ctx.people(), ("email",))
            if m and m["id"] not in [p["id"] for p in d["people"]]:
                d["people"].append({"id": m["id"], "name": m["full_name"]})
            elif not m:
                d["pending_names"].append(mail[0].split("@")[0].replace(".", " ").title())
        if d["pending_names"]:
            n = d["pending_names"][0]
            if not ctx.is_admin:
                d["pending_names"].pop(0)
                st["asked"] = "who"
                return _out(st, f"I can't find “{n}”. Only an admin can add new employees; ask them to, or pick someone who's already in the system.", engine=engine)
            if email and "@" in email:
                d["pending_names"].pop(0)
                return _out(st, f"I can't find “{n}” in the system. Add them as a new employee?", engine=engine,
                            proposal=_user_proposal(email.strip(), n.strip().title()))
            d["awaiting_email_for"] = n
            st["asked"] = "email"
            return _out(st, f"I can't find “{n}”. If they're new, send me their email address and I'll add them, or give someone else's name.", engine=engine)
        if not d["people"]:
            st["asked"] = "who"
            return _out(st, "Who should be assigned? Give a name (or “done”).", quick=["done"], engine=engine)
    elif asked == "email":
        mail = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", msg)
        n = d.get("awaiting_email_for", "")
        if mail and n:
            d["pending_names"] = [x for x in d["pending_names"] if x != n]
            d.pop("awaiting_email_for", None)
            st["asked"] = None
            return _out(st, f"Add {n.title()} as a new employee?", proposal=_user_proposal(mail[0], n.strip().title()), quick=["Create", "Cancel"], engine=engine)
        # a different name instead
        d["pending_names"] = []
        d.pop("awaiting_email_for", None)
        st["asked"] = None
        return _step_assignments(st, msg, ctx)
    # ---- position
    if "position" not in d:
        pm = None
        txt = (ai or {}).get("position") if ai else None
        cand = txt if isinstance(txt, str) and txt.strip() else msg
        pm, cands = best_match(cand, st["positions"], ("name",))
        if not pm:
            for p in st["positions"]:
                if _norm(p["name"]) in _norm(msg):
                    pm = p
                    break
        if pm:
            d["position"] = pm
        elif len(st["positions"]) == 1:
            d["position"] = st["positions"][0]
    if "position" not in d:
        st["asked"] = "position"
        who = ", ".join(p["name"] for p in d["people"])
        return _out(st, f"Which position for {who}? " + ", ".join(p["name"] for p in st["positions"]) + ".", quick=[p["name"] for p in st["positions"]][:6], engine=engine)
    # ---- dates
    if "start" not in d or "end" not in d:
        low = msg.lower()
        whole = bool((ai or {}).get("whole_project")) or bool(re.search(r"whole|entire|full project|project dates|same dates|throughout|all along", low))
        dates = [x.isoformat() for x in find_dates(msg, ctx.today)]
        if ai:
            ds = [x for x in (_iso(ai.get("start_date")), _iso(ai.get("end_date"))) if x]
            dates = [x.isoformat() for x in ds] or dates
        if whole and sd and ed:
            d["start"], d["end"] = sd, ed
        elif len(dates) >= 2:
            d["start"], d["end"] = dates[0], dates[1]
        elif len(dates) == 1:
            if asked == "end" or ("start" in d):
                d["end"] = dates[0]
            else:
                d["start"] = dates[0]
                if asked == "end_only":
                    d["end"] = dates[0]
    if "start" not in d or "end" not in d:
        st["asked"] = "end" if "start" in d else "dates"
        hint = f" Say “whole project” for {_fmt(sd)} to {_fmt(ed)}." if sd and ed else ""
        q = "And until when? (end date, e.g. 30-06-2027)" if "start" in d else "From when to when? e.g. 01-01-2027 to 30-06-2027." + hint
        return _out(st, q, quick=(["whole project"] if sd and ed else []), engine=engine)
    if d["end"] < d["start"]:
        d.pop("end"); st["asked"] = "end"
        return _out(st, "The end date is before the start date. Until when?", engine=engine)
    # ---- one proposal per person, in turn
    st["queue"] = [{"id": p["id"], "name": p["name"], "position": d["position"], "start": d["start"], "end": d["end"]} for p in d["people"]]
    st["draft"], st["asked"] = {}, None
    return _next_assignment(st, ctx, engine)


def _next_assignment(st: dict, ctx: _Ctx, engine: str = "rules", prefix: str = "") -> SetupTurnOut:
    if st["queue"]:
        q = st["queue"][0]
        left = len(st["queue"]) - 1
        return _out(st, prefix + "Create this assignment?" + (f" ({left} more after this.)" if left else ""),
                    proposal=_assignment_proposal(st, {"id": q["id"], "name": q["name"]}, q["position"], q["start"], q["end"]), quick=["Create", "Skip"], engine=engine)
    st["draft"], st["asked"] = {}, None
    more = " Say “create task” to add a task for someone's assignment period." if st.get("assigned_info") else ""
    return _out(st, prefix + "Anyone else to assign? Give a name, or say “done”." + more, quick=(["create task"] if more else []) + ["done"], engine=engine)


def _finish(st: dict, ctx: _Ctx) -> SetupTurnOut:
    st["step"], st["asked"], st["draft"] = "done", None, {}
    p = st["project"] or {}
    lines = [f"• Project: {p.get('name', '—')}" + (f" ({p['project_code']})" if p.get("project_code") else "")]
    lines.append("• Positions: " + (", ".join(x["name"] for x in st["positions"]) or "—"))
    lines.append(f"• Bill codes set: {len(st['lines'])}")
    lines.append(f"• People assigned: {len(st['assigned'])}" + (" (" + ", ".join(st["assigned"][:8]) + ")" if st["assigned"] else ""))
    ntask = st["created"].count("task")
    if ntask:
        lines.append(f"• Tasks created: {ntask}")
    return _out(st, "All set. Here's what we did:\n" + "\n".join(lines) + "\n\nYou can say “start over” to set up another project.", quick=["start over"], finished=True)


# ------------------------------------- events -------------------------------------

def _on_event(st: dict, ev, ctx: _Ctx) -> SetupTurnOut:
    pend = st.get("pending") or {}
    kind = ev.kind or pend.get("kind")
    res = ev.result if isinstance(ev.result, dict) else ({"items": ev.result} if isinstance(ev.result, list) else {})
    if ev.type == "failed" and kind == "bill_code" and "already exists" in (ev.error or ""):
        # Taken code: say who has it and ask for a different one (retrying the same code could never work).
        st["draft"], st["asked"] = {}, "bill_code"
        return _out(st, f"{(ev.error or '')[:300]}\nWhich other bill code (and rate) should I use for this position?", quick=["skip"])
    if ev.type == "failed":
        return _out(st, f"That didn't work: {(ev.error or 'unknown error')[:300]}\nTell me what to change, or say “retry”.", quick=["retry"], keep_pending=True)
    if ev.type == "cancelled":
        return _cancelled(st, ctx, pend)
    # ---- created
    if kind == "project":
        st["project"] = {"id": res.get("id"), "name": res.get("name") or st["draft"].get("name"), "project_code": res.get("project_code"),
                         "start_date": res.get("start_date") or st["draft"].get("start_date"), "end_date": res.get("end_date") or st["draft"].get("end_date"),
                         "organization_name": res.get("organization_name") or st["draft"].get("organization_name") or ctx_org_name(ctx, res.get("organization_id"))}
        st["created"].append(f"project {st['project']['name']}")
        st["step"], st["asked"], st["draft"] = "positions", None, {}
        code = f" ({res['project_code']})" if res.get("project_code") else ""
        return _out(st, f"Project “{st['project']['name']}”{code} is created.\n\n" + _positions_question(ctx), quick=_position_quick(ctx))
    if kind == "position":
        name = res.get("name") or (st["pos_queue"][0] if st["pos_queue"] else "")
        if res.get("id"):
            st["positions"].append({"id": res["id"], "name": name})
        if st["pos_queue"]:
            st["pos_queue"].pop(0)
        return _next_position_or_on(st, ctx, prefix=f"Created position “{name}”.\n\n")
    if kind == "bill_code":
        d = st["draft"]
        code = res.get("code") or d.get("new_code")
        if res.get("id"):
            st["extra_codes"].append({"id": res["id"], "code": code, "description": res.get("description")})
            d["code"] = {"id": res["id"], "code": code}
        d.pop("new_code", None)
        pos = st["positions"][st["bc_i"]]
        rate, pct = _rate_and_overtime(d.pop("code_rest", "") or "")
        if d.get("rate") is not None:
            rate = d["rate"]
        d.pop("description", None)
        if pct is not None:
            d["overtime_percent"], d["overtime_done"] = pct, True
        if rate is not None:
            d["rate"] = rate
            if d.get("overtime_done"):
                return _bill_proposal(st, ctx, pos)
            st["asked"] = "overtime"
            return _out(st, f"Bill code {code} created. Is overtime billed at a different rate? Give the percent of the normal rate (e.g. 150), or say “no”.", quick=["150", "no"])
        st["asked"] = "rate"
        return _out(st, f"Bill code {code} created. What hourly rate for {pos['name']}?")
    if kind == "project_bill_codes":
        sent = ev.request_body if isinstance(ev.request_body, dict) else {}
        body = sent.get("bill_codes") or (pend.get("request") or {}).get("body", {}).get("bill_codes") or []
        if body:
            st["lines"] = body  # exactly what was saved, including anything the user edited on the card
        st["created"].append("bill code")
        st["bc_i"] += 1
        st["draft"], st["asked"] = {}, None
        return _bill_question(st, ctx, prefix="Saved.\n\n")
    if kind == "approvers":
        st["created"].append("approvers")
        return _go_assignments(st, ctx, prefix="Approval hierarchy saved.\n\n")
    if kind == "user":
        u = res.get("user") if isinstance(res.get("user"), dict) else res
        d = st["draft"]
        if u.get("id"):
            d.setdefault("people", []).append({"id": u["id"], "name": u.get("full_name") or "New employee"})
        st["created"].append("employee")
        tp = f" Their temporary password is shown on the card in the app." if res.get("temporary_password") else ""
        if d.get("pending_names"):
            return _step_assignments(st, "", ctx)
        st["asked"] = None
        return _step_assignments_continue(st, ctx, prefix=f"Added {u.get('full_name', 'the employee')}.{tp}\n\n")
    if kind == "assignment":
        q = st["queue"].pop(0) if st["queue"] else None
        if q:
            st["assigned"].append(q["name"])
            st["assigned_info"].append({"id": q["id"], "name": q["name"], "start": q["start"], "end": q["end"]})
        st["created"].append("assignment")
        return _next_assignment(st, ctx, prefix=f"Assigned {q['name'] if q else 'them'}.\n\n")
    if kind == "task":
        name = (st.get("task") or {}).get("who", {}).get("name") or "them"
        st["created"].append("task")
        return _task_prompt(st, f"Task created for {name}.\n\n")
    return _out(st, "Done. What next?")


def _step_assignments_continue(st: dict, ctx: _Ctx, prefix: str = "") -> SetupTurnOut:
    d = st["draft"]
    st["asked"] = None
    if "position" not in d:
        if len(st["positions"]) == 1:
            d["position"] = st["positions"][0]
        else:
            st["asked"] = "position"
            return _out(st, prefix + f"Which position for {', '.join(p['name'] for p in d['people'])}? " + ", ".join(p["name"] for p in st["positions"]) + ".",
                        quick=[p["name"] for p in st["positions"]][:6])
    sd, ed = _project_dates(st)
    if "start" not in d or "end" not in d:
        st["asked"] = "dates"
        return _out(st, prefix + "From when to when? e.g. 01-01-2027 to 30-06-2027." + (f" Say “whole project” for {_fmt(sd)} to {_fmt(ed)}." if sd and ed else ""),
                    quick=(["whole project"] if sd and ed else []))
    st["queue"] = [{"id": p["id"], "name": p["name"], "position": d["position"], "start": d["start"], "end": d["end"]} for p in d["people"]]
    st["draft"] = {}
    return _next_assignment(st, ctx, prefix=prefix)


def _cancelled(st: dict, ctx: _Ctx, pend: dict) -> SetupTurnOut:
    kind = pend.get("kind")
    st["pending"] = None
    if kind == "project":
        return _out(st, "No problem. What should I change? (name, client, dates, hours…) Or say “start over”.", quick=["start over"])
    if kind == "position":
        if st["pos_queue"]:
            st["pos_queue"].pop(0)
        return _next_position_or_on(st, ctx, prefix="Skipped that position.\n\n")
    if kind == "bill_code":
        st["draft"] = {}
        st["asked"] = None
        return _bill_question(st, ctx, prefix="Okay.\n\n")
    if kind == "project_bill_codes":
        st["draft"] = {}
        return _bill_question(st, ctx, prefix="Okay, not saved.\n\n")
    if kind == "approvers":
        return _go_approvers(st, ctx, prefix="Okay.\n\n")
    if kind == "user":
        st["draft"]["pending_names"] = []
        return _out(st, "Okay, I didn't add them. Who else should be assigned? Or say “done”.", quick=["done"])
    if kind == "assignment":
        if st["queue"]:
            st["queue"].pop(0)
        return _next_assignment(st, ctx, prefix="Skipped.\n\n")
    if kind == "task":
        return _task_prompt(st, "Okay, no task.\n\n")
    return _out(st, "Okay.")


# ------------------------------------- the turn -------------------------------------

def greeting(ctx: _Ctx, st: dict) -> SetupTurnOut:
    who = ctx.me["name"].split(" ")[0] if ctx.me["name"] else "there"
    st["asked"] = None
    return _out(st, f"Hi {who}! I'll help you set up a project step by step: the project, its positions, bill codes and rates, who approves timesheets, and who works on it. "
                "I'll show you each item and create it only when you say so.\n\nStart with the project: what is it called? "
                "(You can give more at once, like “Apollo for Acme, 01-01-2027 to 30-06-2027”.)",
                quick=["Use an existing project"] if ctx.projects else [])


# ------------------------------------- tasks for an assignment period -------------------------------------

_TASK_RE = re.compile(r"^(?:please\s+)?(?:create|add|make|new)\s+(?:a\s+|an\s+|new\s+|another\s+|the\s+)*tasks?\b\s*(?:called|named|for|:|-)?\s*(.*)$", re.I | re.S)


def _task_prompt(st: dict, prefix: str = "") -> SetupTurnOut:
    st["task"], st["draft"], st["asked"] = {}, {}, None
    return _out(st, prefix + "Anyone else to assign? Give a name, say “create task” for another task, or say “done”.", quick=["create task", "done"])


def _start_task(st: dict, ctx: _Ctx, rest: str) -> SetupTurnOut:
    people = st.get("assigned_info") or []
    if not people:
        st["step"], st["draft"], st["asked"], st["task"] = "assignments", {}, None, {}
        return _out(st, "Nobody is assigned to this project yet, and a task follows a person's assignment period. Who should be assigned first? Give a name, or several.")
    st["step"] = "assignments"
    t = st["task"] = {"name": None, "who": None}
    rest = rest.strip(" .:-")
    low = rest.lower()
    hit = [p for p in people if p["name"].lower() in low]
    if hit:
        t["who"] = hit[0]
        rest = re.sub(re.escape(hit[0]["name"]), " ", rest, flags=re.I)
        rest = re.sub(r"^(?:\s*(?:for|to|assigned to)\s+)|(?:\s+(?:for|to)\s*)$", " ", rest.strip(), flags=re.I)
    elif len(people) == 1:
        t["who"] = people[0]
    t["name"] = _cap(re.sub(r"^(?:called|named)\s+", "", rest.strip(" .:-\"'"), flags=re.I), 255) or None
    return _task_next(st)


def _task_next(st: dict) -> SetupTurnOut:
    t, people = st["task"], st["assigned_info"]
    if not t.get("who"):
        st["asked"] = "task_who"
        return _out(st, "Which assignment is the task for? " + ", ".join(f"{p['name']} ({_fmt(p['start'])} to {_fmt(p['end'])})" for p in people[:8]) + ".",
                    quick=[p["name"] for p in people[:6]] + ["cancel"])
    if not t.get("name"):
        st["asked"] = "task_name"
        w = t["who"]
        return _out(st, f"What's the task called? It will be for {w['name']}, {_fmt(w['start'])} to {_fmt(w['end'])}.", quick=["cancel"])
    w = t["who"]
    st["asked"] = None
    return _out(st, "Create this task?", quick=["Create", "Skip"], proposal={
        "kind": "task", "title": f"Create task for {w['name']}?",
        "summary": [*_project_lines(st), ["Owner", w["name"]], ["Period", f"{_fmt(w['start'])} to {_fmt(w['end'])}"]],
        "fields": [_f("name", "Task name", t["name"], required=True), _f("start_date", "From", w["start"], "date"), _f("due_date", "Due", w["end"], "date"),
                   _f("estimated_hours", "Estimated hours", "", "number")],
        "request": {"method": "POST", "path": f"/projects/{st['project']['id']}/tasks",
                    "body": {"name": t["name"], "owner_id": w["id"], "start_date": w["start"], "due_date": w["end"], "is_milestone": False, "status": "todo"}}})


def _task_answer(st: dict, msg: str, ctx: _Ctx) -> SetupTurnOut:
    t, w = st["task"], _words(msg)
    if w in ("cancel", "no", "skip", "nevermind", "never mind", "done", "none"):
        return _task_prompt(st, "Okay, no task.\n\n")
    if st["asked"] == "task_who":
        m, cands = best_match(msg, [{"full_name": p["name"], **p} for p in st["assigned_info"]], ("full_name",))
        if not m:
            return _out(st, "I didn't catch who. " + ", ".join(p["name"] for p in st["assigned_info"][:8]) + ".", quick=[p["name"] for p in st["assigned_info"][:6]] + ["cancel"])
        t["who"] = {k: m[k] for k in ("id", "name", "start", "end")}
    else:
        t["name"] = _cap(msg.strip(" .\"'"), 255)
    return _task_next(st)


# ------------------------------------- going back / changing an earlier step -------------------------------------

_STEPS = ["project", "positions", "bill_codes", "approvers", "assignments"]
_NAV_TARGETS = [("project", r"project(?!\s+position)"), ("positions", r"positions?|roles?"),
                ("bill_codes", r"bill\s*codes?|rates?|billing"), ("approvers", r"approv\w*|hierarch\w*"),
                ("assignments", r"people|employees?|assign\w*|team|members?")]
_NAV_VERB = r"(?:go(?:\s+back)?\s+to|back\s+to|return\s+to|returning\s+to|take\s+me\s+to|switch\s+to|jump\s+to|redo|revisit|change|edit)"
_NOT_TITLE = r"(?!\s+(?:lead|manager|coordinator|head|owner|admin|analyst|engineer|developer|tester|architect)\b)"


def _first_open_pos(st: dict) -> int:
    """Index of the first position that has no bill code line yet (0 when none are set)."""
    have = {l.get("role_id") for l in st.get("lines", [])}
    for i, p in enumerate(st.get("positions", [])):
        if p.get("id") not in have:
            return i
    return len(st.get("positions", []))


def _nav_target(msg: str, step: str) -> Optional[str]:
    low = " ".join(msg.lower().split())
    w = _words(msg)
    if w in ("back", "go back", "previous", "previous step", "step back", "go to previous step", "go back to previous step", "one step back"):
        i = _STEPS.index(step) if step in _STEPS else 0
        return _STEPS[max(i - 1, 0)]
    # "create new assignment" / "add more people" while setting up people: stay on that step and ask again
    if re.match(r"^(?:create|add|new|another)\b.{0,25}\b(?:assignments?|people|employees?)\b", low) and not re.search(r"@|\bas\b", low):
        return "assignments"
    m = re.search(_NAV_VERB + r"\b(.{0,160})", low)
    if not m:
        return None
    best = None
    for tgt, pat in _NAV_TARGETS:
        k = re.search(r"\b(?:" + pat + r")\b" + _NOT_TITLE, m.group(1))
        if k and (best is None or k.start() < best[0]):
            best = (k.start(), tgt)
    return best[1] if best else None


def _go_back(st: dict, ctx: _Ctx, target: str) -> SetupTurnOut:
    st["pending"], st["draft"], st["asked"], st["queue"], st["pos_queue"] = None, {}, None, [], []
    if target == "project":
        proj = st.get("project")
        st = new_state()
        st["step"], st["asked"] = "project", "name"
        names = ", ".join(p["name"] for p in ctx.projects[:10])
        return _out(st, "Okay, back to the project. " + ("Which one do you want to work on? " + names + "\nOr give a new project name." if names else "What should the project be called?")
                    + (f"\n(You were working on “{proj['name']}”.)" if proj else ""), quick=[p["name"] for p in ctx.projects[:6]])
    if not st.get("project"):
        return _step_project(st, "", ctx)
    if target == "positions":
        st["step"] = "positions"
        have = ", ".join(p["name"] for p in st["positions"])
        return _out(st, "Okay, back to the positions." + (f" So far on this project: {have}." if have else "") + "\n" + _positions_question(ctx)
                    + "\nSay “done” to carry on.", quick=["done"])
    if target == "bill_codes":
        if not st["positions"]:
            st["step"] = "positions"
            return _out(st, "There are no positions yet, so let's start there.\n" + _positions_question(ctx))
        st["step"], st["bc_i"] = "bill_codes", _first_open_pos(st)
        if st["bc_i"] >= len(st["positions"]):
            return _out(st, "Every position already has a bill code on this project. To change a saved rate, edit it under “Bill codes & rates” on the project's Edit page; "
                        "or say “approvers” or “people” to carry on.", quick=["approvers", "people"])
        return _bill_question(st, ctx, prefix="Okay, back to the bill codes.\n\n")
    if target == "approvers":
        return _go_approvers(st, ctx, prefix="Okay, back to the approval hierarchy.\n\n")
    return _go_assignments(st, ctx, prefix="Okay, back to the people.\n\n")


def turn(inp: SetupTurnIn, actor: dict, today: Optional[date] = None) -> SetupTurnOut:
    today = today or date.today()
    ctx = _Ctx(inp, actor, today)
    msg = (inp.message or "").strip()
    st = _clean_state(inp.state)
    if inp.state is None and not msg and not inp.event:
        return greeting(ctx, st)
    if inp.event:
        return _on_event(st, inp.event, ctx)
    w = _words(msg)
    if w in RESTART_WORDS:
        return greeting(ctx, new_state())
    pend = st.get("pending")
    if pend:
        if w in YES_WORDS:
            return SetupTurnOut(reply="Creating it…", state=st, proposal=SetupProposal(**pend), execute=True, quick_replies=[])
        if w in RETRY_WORDS:
            return SetupTurnOut(reply="Trying again…", state=st, proposal=SetupProposal(**pend), execute=True, quick_replies=[])
        if w in ("cancel", "no", "skip", "skip this one", "change", "change something", "use a different code", "nope"):
            return _cancelled(st, ctx, pend)
        st["pending"] = None  # the user is correcting the draft by typing
    # Tasks for an assignment period
    if st.get("project") and st.get("task") and st.get("asked") in ("task_who", "task_name"):
        return _task_answer(st, msg, ctx)
    tm = _TASK_RE.match(msg) if st.get("project") and st["step"] in ("assignments", "done", "approvers") else None
    if tm:
        return _start_task(st, ctx, tm.group(1))
    # Going back / changing an earlier step works from anywhere
    if st["step"] not in ("done",) and not inp.event:
        tgt = _nav_target(msg, st["step"])
        if tgt:
            return _go_back(st, ctx, tgt)
    # Step-level commands that work anywhere
    if st["step"] == "project" and w == "use an existing project":
        if not ctx.projects:
            return _out(st, "There are no existing projects yet. What should the new one be called?")
        st["asked"] = "name"
        return _out(st, "Which project? " + ", ".join(p["name"] for p in ctx.projects[:10]), quick=[p["name"] for p in ctx.projects[:6]])
    if st["step"] == "done":
        return greeting(ctx, new_state())
    step = st["step"]
    if step == "project":
        return _step_project(st, msg, ctx)
    if not st.get("project"):
        st["step"] = "project"
        return _step_project(st, msg, ctx)
    if step == "positions":
        return _step_positions(st, msg, ctx)
    if step == "bill_codes":
        return _step_bill_codes(st, msg, ctx)
    if step == "approvers":
        return _step_approvers(st, msg, ctx)
    if step == "assignments":
        return _step_assignments(st, msg, ctx)
    return greeting(ctx, new_state())


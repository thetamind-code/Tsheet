"""Input guard: refuses script / HTML injection in JSON request bodies before they reach any endpoint.

Why: React shows text escaped and every SQL value is a bound parameter, so typed text can't run in the browser or the
database today. This guard keeps such content out of the data altogether (exports, e-mails, PDFs and the mobile app
are not React), and gives the person a clear message instead of storing `</script>` in a project name.

What it rejects (HTTP 422, the app's usual error envelope; nothing is silently changed):
  1. Active content in ANY text field: <script>/<iframe>/<object>/<embed>/<style>/<link>/<meta>/<base>/<form>/<svg>/<math>
     tags, event-handler attributes inside a tag (<img src=x onerror=...>), javascript:/vbscript: URLs that carry code,
     data:text/html, entity-encoded <script. Normal rich text (<p>, <b>, <ul> ...) is NOT touched: the rich-text
     fields are sanitised by their own whitelist.
  2. Control characters (NUL etc.) in any field.
  3. In plain-text name fields (STRICT_KEYS), any < or > and line breaks.
  4. On CREATING a project (POST /api/v1/projects): "name" and "client_name" may only contain letters, numbers, spaces
     and . & _ -  ; "start_date" and "end_date" are required, and the end can't be before the start. Updates are not
     restricted, so older projects such as "Billing (T&M)" stay editable.
  5. On CREATING a user (POST /api/v1/users): "full_name" may only contain letters, numbers, spaces and . & _ - ' (apostrophes
     are allowed in people's names).
Password and token fields are exempt: a password may legitimately contain < or >.

SQL injection: the real protection is that every query binds its values as parameters (nothing typed is ever put into
the SQL text), and that stays the protection. On top of that this guard refuses text that is shaped like an ATTACK -
a quote followed by a tautology (' OR '1'='1), UNION SELECT, a stacked statement ('; DROP TABLE x), time-based or
exfiltration functions (SLEEP(5), WAITFOR DELAY, LOAD_FILE, information_schema) - after removing tags, decoding
&entities; and %encoding and dropping /* comments */, which are the usual ways of hiding one. Words alone are fine:
"updated the SELECT query" or "dropped the old table" is ordinary work text and is accepted.

Add it in app/main.py BEFORE the other add_middleware lines: the first one added is the innermost, so rate limiting and the
request id wrap it and CORS headers still reach its error responses:
    from app.gateway.input_guard import InputGuardMiddleware
    app.add_middleware(InputGuardMiddleware)
"""
import html
import json
import re
import uuid
from typing import Any, Optional
from urllib.parse import unquote

MAX_BODY = 5 * 1024 * 1024   # JSON bodies are small; file uploads are multipart and not inspected here
MAX_DEPTH = 12
_METHODS = {"POST", "PUT", "PATCH"}

# Fields whose value is a secret: never inspected.
EXEMPT_KEYS = frozenset({
    "password", "new_password", "current_password", "old_password", "confirm_password",
    "token", "access_token", "refresh_token", "id_token", "credential", "client_secret", "secret",
})
# Plain-text name-like fields: no angle brackets or line breaks at all.
STRICT_KEYS = frozenset({"name", "full_name", "client_name", "task_name", "title", "code", "bill_code", "position_code", "project_code", "project_name"})

_SPACED = lambda w: r"\s*".join(w)  # noqa: E731  (browsers ignore tabs/newlines inside a URL scheme: "java\tscript:")
_ACTIVE = re.compile(
    r"<\s*/?\s*(?:script|iframe|frame|frameset|object|embed|applet|style|link|meta|base|form|svg|math)\b"
    r"|<[^>]*[\s/\"'`]on[a-z]{3,20}\s*="                                   # <img src=x onerror=...>
    r"|\b" + _SPACED("javascript") + r"\s*:\s*[\w$.]+\s*[(.=\[`]"           # javascript:alert(1)   (not "JavaScript: Migration")
    r"|\b" + _SPACED("vbscript") + r"\s*:"
    r"|\bdata\s*:\s*text/html"
    r"|&#x?0*(?:60|3c)\s*;?\s*/?\s*script",                                  # &#60;script
    re.IGNORECASE,
)
_Q = r"['\"`]"
_SQLI = [re.compile(p, re.IGNORECASE) for p in (
    # a quote that closes the string, then a boolean tautology:  ' OR '1'='1   " or ""="   ') OR ('a'='a   ' AND 1=1
    _Q + r"\s*\)?\s*\b(?:or|and)\b\s*\(?\s*" + _Q + r"?[\w ]{0,20}" + _Q + r"?\s*(?:=|<>|!=|\blike\b)\s*\(?\s*" + _Q + r"?\w{0,20}",
    # tautologies without a quote:  OR 1=1   AND 2 = 2   OR 'a'='a'
    r"\b(?:or|and)\s+(\d{1,6})\s*=\s*\1\b",
    r"\b(?:or|and)\s+(['\"`])\w{0,10}\1\s*=\s*\1\w{0,10}\1",
    # UNION-based extraction
    r"\bunion\b(?:\s+all|\s+distinct)?\s+select\b",
    # stacked statements:  ; DROP TABLE x   ; DELETE FROM x   ; UPDATE x SET   ; EXEC(...)   ; SELECT a FROM b
    r";\s*(?:drop\s+(?:table|database|schema|index|view|user)\b|truncate\s+table\b|delete\s+from\b|insert\s+into\b"
    r"|update\s+[\w.`\"\[\]]+\s+set\b|alter\s+(?:table|user)\b|create\s+(?:table|user|database)\b|exec(?:ute)?\s*[\s(]\s*\w"
    r"|shutdown\b|grant\s+\w+|select\s+[\w*(][^;]{0,60}\bfrom\b)",
    # time-based / blind / out-of-band / schema discovery
    r"\b(?:or|and)\s*\(?\s*(?:sleep|benchmark|pg_sleep|randomblob)\s*\(",
    r"['\";`]\s*(?:sleep|benchmark|pg_sleep)\s*\(\s*\d",
    r"\bwaitfor\s+delay\b", r"\bxp_cmdshell\b", r"\bload_file\s*\(", r"\binto\s+(?:out|dump)file\b",
    r"\binformation_schema\b", r"\b(?:extractvalue|updatexml)\s*\(", r"\b(?:or|and)\s*\(\s*select\b",
    # a quote followed by a SQL comment at the very end:  admin'--   ' or 1=1 #
    _Q + r"\s*\)?\s*(?:--|#)\s*$",
)]
_TAGS = re.compile(r"<[^>]{0,2000}>")
_BLOCK_COMMENT = re.compile(r"/\*.{0,200}?\*/", re.DOTALL)
_MYSQL_EXEC_COMMENT = re.compile(r"/\*!\d{0,6}(.{0,200}?)\*/", re.DOTALL)  # /*!50000 OR */ is EXECUTED by MySQL: keep what is inside


def _sql_views(text: str) -> list[str]:
    """The text as an attacker would hide it: tags removed (as a space and as nothing, so 'O<b>R</b>' still reads OR),
    &entities; decoded, %27-style escapes decoded, /* comments */ dropped, whitespace collapsed."""
    if not any(c in text for c in "<&%") and "/*" not in text:
        return [text]
    views = []
    for tag_repl in (" ", ""):
        t = html.unescape(_TAGS.sub(tag_repl, text)).replace("\xa0", " ")
        if "%" in t:
            t = unquote(t)
        views.append(re.sub(r"\s+", " ", _BLOCK_COMMENT.sub(" ", _MYSQL_EXEC_COMMENT.sub(r" \1 ", t))))
    return views


def sql_injection_looks_like(text: str) -> bool:
    return any(p.search(v) for v in _sql_views(text) for p in _SQLI)


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_STRICT = re.compile(r"[<>\r\n]")


# Per-endpoint field rules: (path, methods, {field: label}). Only top-level fields of the JSON body are checked.
_NAME_ONLY = re.compile(r"^[\w&.\- ]+$")  # letters, digits (any language), "_", "&", ".", "-" and spaces
FIELD_RULES = [
    {
        "path": re.compile(r"^/api/v1/projects/?$"),
        "methods": frozenset({"POST"}),
        "required": {"start_date": "Start date", "end_date": "End date"},
        "names": {"name": "Project name", "client_name": "Client name"},
        "order": ("start_date", "end_date"),  # (earlier, later)
    },
    {
        "path": re.compile(r"^/api/v1/users/?$"),
        "methods": frozenset({"POST"}),
        "names": {"full_name": "Full name"},
        "person": True,
    },
]


_PERSON_ONLY = re.compile(r"^[\w&.\-'\u2019 ]+$")  # a name plus apostrophes (straight or typographic)


def name_chars_problem(label: str, value: str, person: bool = False) -> Optional[str]:
    """Message when a (non-empty) name uses a character outside letters, numbers, spaces and . & _ -
    (people's names may also use an apostrophe); else None."""
    value = (value or "").strip()
    if not value:
        return None
    if person:
        if not _PERSON_ONLY.match(value):
            return f"{label} can only use letters, numbers, spaces and these characters: . & _ - '"
    elif not _NAME_ONLY.match(value):
        return f"{label} can only use letters, numbers, spaces and these characters: . & _ -"
    return None


def person_name_problem(label: str, value: str) -> Optional[str]:
    return name_chars_problem(label, value, person=True)


def check_fields(path: str, method: str, data: Any) -> Optional[str]:
    if not isinstance(data, dict):
        return None
    for rule in FIELD_RULES:
        if method not in rule["methods"] or not rule["path"].match(path):
            continue
        for key, label in rule.get("required", {}).items():
            value = data.get(key)
            if not (isinstance(value, str) and value.strip()):
                return f"{label} is required."
        for key, label in rule.get("names", {}).items():
            value = data.get(key)
            problem = name_chars_problem(label, value, rule.get("person", False)) if isinstance(value, str) else None
            if problem:
                return problem
        first, last = rule.get("order", (None, None))
        if first and isinstance(data.get(first), str) and isinstance(data.get(last), str) and data[last][:10] < data[first][:10]:
            return "End date can't be before the start date."
    return None


_LABELS = {"employee_comment": "Weekly summary", "manager_comment": "Manager comment", "comment": "Comment"}


def _label(key: Optional[str]) -> str:
    if not key:
        return "The request"
    if key in _LABELS:
        return _LABELS[key]
    words = key.replace("_", " ").strip()
    return words[:1].upper() + words[1:]


label_for = _label  # public name for other modules (the import service uses it for its messages)


def check_text(key: Optional[str], value: str) -> Optional[str]:
    """The message to show if this value must be refused, else None."""
    if key in EXEMPT_KEYS:
        return None
    if _CONTROL.search(value):
        return f"{_label(key)} contains characters that aren't allowed."
    if _ACTIVE.search(value):
        return f"{_label(key)} can't contain scripts or HTML code."
    if sql_injection_looks_like(value):
        return f"{_label(key)} can't contain SQL commands or injection patterns."
    if key in STRICT_KEYS and _STRICT.search(value):
        return f"{_label(key)} can't contain the characters < or > or line breaks."
    return None


def scan(node: Any, key: Optional[str] = None, depth: int = 0) -> Optional[str]:
    if depth > MAX_DEPTH:
        return "That request is nested too deeply."
    if isinstance(node, str):
        return check_text(key, node)
    if isinstance(node, dict):
        for k, v in node.items():
            problem = scan(v, k if isinstance(k, str) else key, depth + 1)
            if problem:
                return problem
    elif isinstance(node, list):
        for item in node:
            problem = scan(item, key, depth + 1)
            if problem:
                return problem
    return None


class InputGuardMiddleware:
    """Pure ASGI middleware (no BaseHTTPMiddleware body-consumption quirks)."""

    def __init__(self, app, max_body: int = MAX_BODY):
        self.app = app
        self.max_body = max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in _METHODS:
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        if b"json" not in headers.get(b"content-type", b"").lower():
            return await self.app(scope, receive, send)

        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.max_body:
                return await self._reject(scope, headers, send, 413, "REQUEST_TOO_LARGE", "That request is too large.")
            chunks.append(chunk)
            if not message.get("more_body"):
                break
        body = b"".join(chunks)

        try:
            data = json.loads(body) if body else None
        except ValueError:
            data = None  # not valid JSON: let the endpoint's own validation answer
        problem = scan(data) if data is not None else None
        problem = problem or check_fields(scope.get("path", ""), scope["method"], data)
        if problem:
            return await self._reject(scope, headers, send, 422, "VALIDATION_ERROR", problem)

        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)

    @staticmethod
    async def _reject(scope, headers: dict, send, status: int, code: str, message: str) -> None:
        # The id RequestIDMiddleware assigned (it wraps this middleware), so the body and the X-Request-ID header agree.
        request_id = (scope.get("state") or {}).get("request_id") or headers.get(b"x-request-id", b"").decode("latin-1")[:64] or uuid.uuid4().hex
        payload = json.dumps({"error": {"code": code, "message": message, "request_id": request_id}}).encode()
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode()),
            (b"x-request-id", request_id.encode("latin-1", "ignore")),
        ]})
        await send({"type": "http.response.body", "body": payload})

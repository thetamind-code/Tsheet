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

SQL-looking text such as  '; DROP TABLE x  is NOT blocked: it is stored as plain text and can't do anything, because
queries never put values into the SQL string.

Add it in app/main.py BEFORE the other add_middleware lines: the first one added is the innermost, so rate limiting and the
request id wrap it and CORS headers still reach its error responses:
    from app.gateway.input_guard import InputGuardMiddleware
    app.add_middleware(InputGuardMiddleware)
"""
import json
import re
import uuid
from typing import Any, Optional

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


def _label(key: Optional[str]) -> str:
    if not key:
        return "The request"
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

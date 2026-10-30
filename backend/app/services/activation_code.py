"""
Activation-code signing and verification.

This file is intentionally duplicated, byte-for-byte, in the standalone
codegen/ app (codegen/activation_code.py) — the two copies are how the
two otherwise-unrelated apps agree on a code's format without sharing any
other code or a network connection. If you change the format here, copy
the same change over there, and keep ACTIVATION_CODE_SECRET identical in
both apps' .env files. See config.py's ACTIVATION_CODE_SECRET for that
half of the story.

A code encodes {plan key, seat count, expiry date, a random id, issue
time} as a base64url JSON body, HMAC-SHA256-signed with the shared
secret. Tsheet never trusts a plan/seat count/expiry a superuser types in
directly — it only trusts what a *valid signature* vouches for, so
nobody without the secret can fabricate a code or edit an existing one's
seat count or expiry.

Format: "AC-<base64url json body>-<32 hex char signature>"
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import date
from typing import TypedDict

PREFIX = "AC"


class ActivationCodePayload(TypedDict):
    plan: str  # license_plans.key this code is for, e.g. "standard"
    seats: int  # number of seats this code is worth
    exp: str  # ISO date ("YYYY-MM-DD") this code stops granting access, inclusive
    id: str  # random per-code identifier (anti-guessing, dedupe)
    iat: int  # unix timestamp the code was generated


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(s: str) -> bytes:
    padding = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + padding)


def _sign(body: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()[:32]


def generate_code(*, plan_key: str, seats: int, expires_at: str, secret: str) -> str:
    """Used only by the standalone codegen app. `expires_at` is an ISO
    date string ("YYYY-MM-DD") — the code grants access through the end
    of that day, and stops the day after."""
    if seats < 1:
        raise ValueError("seats must be at least 1")
    try:
        date.fromisoformat(expires_at)
    except ValueError as exc:
        raise ValueError("expires_at must be an ISO date (YYYY-MM-DD)") from exc
    payload: ActivationCodePayload = {
        "plan": plan_key,
        "seats": seats,
        "exp": expires_at,
        "id": secrets.token_hex(4),
        "iat": int(time.time()),
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _sign(body, secret)
    return f"{PREFIX}-{body}-{signature}"


def decode_and_verify(code: str, *, secret: str) -> ActivationCodePayload:
    """Used only by Tsheet's backend. Raises ValueError if the code is
    malformed or its signature doesn't check out — meaning it wasn't
    produced by someone holding the shared secret.

    Split from the *right* for the body/signature boundary: base64url can
    itself contain '-' characters (it's the base64url "+"), so a naive
    split(\"-\") from the left can cut the body at the wrong point. The
    signature is a fixed-length hex digest and never contains '-', so
    rpartition on the last '-' is unambiguous."""
    prefix, sep, rest = code.strip().partition("-")
    if not sep or prefix != PREFIX:
        raise ValueError("That doesn't look like a valid activation code.")
    body, sep, signature = rest.rpartition("-")
    if not sep or not body or not signature:
        raise ValueError("That doesn't look like a valid activation code.")
    expected = _sign(body, secret)
    if not hmac.compare_digest(signature, expected):
        raise ValueError(
            "This activation code's signature doesn't check out — it wasn't issued by the license generator."
        )
    try:
        payload = json.loads(_b64decode(body))
    except Exception as exc:
        raise ValueError("This activation code is malformed.") from exc
    if not isinstance(payload, dict) or "plan" not in payload or "seats" not in payload or "exp" not in payload:
        raise ValueError("This activation code is malformed.")
    if not isinstance(payload["seats"], int) or payload["seats"] < 1:
        raise ValueError("This activation code has an invalid seat count.")
    try:
        date.fromisoformat(payload["exp"])
    except (TypeError, ValueError) as exc:
        raise ValueError("This activation code has an invalid expiry date.") from exc
    return payload  # type: ignore[return-value]


def as_iso_date(expires_at) -> str:
    """Normalizes an `expires_at` value to a plain ISO string ("YYYY-MM-DD")
    regardless of which DB engine produced it. SQLite's `TEXT` column
    always comes back as a str, but MySQL's `DATE` column comes back from
    the driver as a real `datetime.date` object — everything downstream
    (Pydantic models, is_expired below) is written assuming a str, so
    every read of this column funnels through here first."""
    if isinstance(expires_at, str):
        return expires_at
    return expires_at.isoformat()


def is_expired(expires_at, *, as_of: date | None = None) -> bool:
    """`expires_at` grants access through the end of that day — this is
    only true again the day *after*. Shared so codegen and Tsheet agree
    on the same inclusive-of-that-day semantics. Accepts either an ISO
    string or a `date` object — see as_iso_date's docstring for why."""
    return (as_of or date.today()) > date.fromisoformat(as_iso_date(expires_at))

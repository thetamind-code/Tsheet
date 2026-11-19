"""
Password hashing and JWT issuance/verification.

Access tokens are short-lived JWTs (HS256) carrying `sub` (user id) and
`role`. Refresh tokens are opaque random strings; only their SHA-256 hash
is stored in the database (`refresh_tokens.token_hash`), so a leaked DB
dump can't be replayed as a live refresh token.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def new_uuid() -> str:
    return str(uuid.uuid4())


def format_datetime(dt: datetime) -> str:
    """
    MySQL-safe datetime string: 'YYYY-MM-DD HH:MM:SS.ffffff', no 'T'
    separator and no timezone suffix (everything here is UTC by
    convention). Also valid to store in SQLite's TEXT column and still
    sorts correctly lexicographically.
    """
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")


def utcnow_iso() -> str:
    return format_datetime(datetime.now(timezone.utc))


# ---------------------------- Access tokens ----------------------------

def create_access_token(user_id: str, role: str, session_id: Optional[str] = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        "jti": new_uuid(),
        "type": "access",
    }
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        if payload.get("type") != "access":
            return None
        return payload
    except JWTError:
        return None


# ---------------------------- Refresh tokens ----------------------------
# Opaque, high-entropy strings. We never store the raw value — only its
# hash — so possession of the DB alone doesn't let you mint sessions.

def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_opaque_token(token: str) -> str:
    """SHA-256 hex digest of an opaque, high-entropy token — the same
    "store only the hash" pattern used for refresh tokens, reused for
    password-reset tokens below so a leaked DB dump can't be replayed as
    a live reset link either."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_refresh_token(token: str) -> str:
    return hash_opaque_token(token)


def refresh_token_expiry() -> str:
    return format_datetime(datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))


# ------------------------ Password reset tokens -------------------------
# Same opaque-token-plus-hash pattern as refresh tokens above, just a much
# shorter lifetime and single-use.

def generate_password_reset_token() -> str:
    return secrets.token_urlsafe(32)


def password_reset_token_expiry() -> str:
    return format_datetime(
        datetime.now(timezone.utc) + timedelta(minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)
    )

"""Raw, parameterized SQL for `oauth_accounts` and `refresh_tokens`."""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


# ------------------------------- OAuth accounts -------------------------------

def get_oauth_account(db: Database, provider: str, provider_user_id: str) -> Optional[dict]:
    return db.fetch_one(
        "SELECT * FROM oauth_accounts WHERE provider = ? AND provider_user_id = ?",
        (provider, provider_user_id),
    )


def link_oauth_account(db: Database, user_id: str, provider: str, provider_user_id: str) -> dict:
    account_id = new_uuid()
    db.execute_write(
        """
        INSERT INTO oauth_accounts (id, user_id, provider, provider_user_id, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (account_id, user_id, provider, provider_user_id, utcnow_iso()),
    )
    return db.fetch_one("SELECT * FROM oauth_accounts WHERE id = ?", (account_id,))


# ------------------------------- Refresh tokens -------------------------------

def store_refresh_token(db: Database, user_id: str, token_hash: str, expires_at: str, session_id: Optional[str] = None) -> str:
    token_id = new_uuid()
    db.execute_write(
        """
        INSERT INTO refresh_tokens (id, user_id, token_hash, expires_at, revoked, created_at, session_id)
        VALUES (?, ?, ?, ?, 0, ?, ?)
        """,
        (token_id, user_id, token_hash, expires_at, utcnow_iso(), session_id or token_id),
    )
    return token_id


def get_refresh_token(db: Database, token_hash: str) -> Optional[dict]:
    return db.fetch_one(
        "SELECT * FROM refresh_tokens WHERE token_hash = ? AND revoked = 0",
        (token_hash,),
    )


def get_refresh_token_any(db: Database, token_hash: str) -> Optional[dict]:
    """Like get_refresh_token, but also returns a token that was already revoked (rotated, logged out, session ended).
    Needed to recognise a token being used a second time."""
    return db.fetch_one("SELECT * FROM refresh_tokens WHERE token_hash = ?", (token_hash,))


def session_last_issued(db: Database, session_id: str):
    """When the newest refresh token of this sign-in was issued (the last rotation), or None."""
    row = db.fetch_one("SELECT MAX(created_at) AS last_issued FROM refresh_tokens WHERE session_id = ?", (session_id,))
    return row["last_issued"] if row else None


def revoke_refresh_token(db: Database, token_hash: str) -> None:
    db.execute_write(
        "UPDATE refresh_tokens SET revoked = 1 WHERE token_hash = ?",
        (token_hash,),
    )


def session_is_live(db: Database, session_id: str) -> bool:
    """True while some refresh token of this sign-in is still unrevoked (it is rotated on each refresh)."""
    return bool(db.fetch_one("SELECT 1 AS x FROM refresh_tokens WHERE session_id = ? AND revoked = 0", (session_id,)))


def revoke_session(db: Database, session_id: str) -> None:
    db.execute_write("UPDATE refresh_tokens SET revoked = 1 WHERE session_id = ?", (session_id,))


def revoke_all_refresh_tokens_for_user(db: Database, user_id: str) -> None:
    db.execute_write(
        "UPDATE refresh_tokens SET revoked = 1 WHERE user_id = ?",
        (user_id,),
    )


# --------------------------- Password reset tokens ---------------------------

def store_password_reset_token(db: Database, user_id: str, token_hash: str, expires_at: str) -> str:
    token_id = new_uuid()
    db.execute_write(
        """
        INSERT INTO password_reset_tokens (id, user_id, token_hash, expires_at, used, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        """,
        (token_id, user_id, token_hash, expires_at, utcnow_iso()),
    )
    return token_id


def get_password_reset_token(db: Database, token_hash: str) -> Optional[dict]:
    return db.fetch_one(
        "SELECT * FROM password_reset_tokens WHERE token_hash = ? AND used = 0",
        (token_hash,),
    )


def mark_password_reset_token_used(db: Database, token_hash: str) -> None:
    db.execute_write(
        "UPDATE password_reset_tokens SET used = 1 WHERE token_hash = ?",
        (token_hash,),
    )


def invalidate_password_reset_tokens_for_user(db: Database, user_id: str) -> None:
    """Called both when a new reset is requested (so an old, unused email
    link can't still be used after a newer one was sent) and after a
    successful reset (so the just-used link's siblings die with it)."""
    db.execute_write(
        "UPDATE password_reset_tokens SET used = 1 WHERE user_id = ? AND used = 0",
        (user_id,),
    )

"""User session management (superuser): who is signed in, and ending those sessions.

A session is a live refresh token (not revoked, not expired). Ending one signs that browser out on its very next
request: access tokens carry their session id and are refused once it is revoked (tokens issued before this was
added have no session id and last until they expire)."""
from datetime import datetime, timezone
from typing import Optional

from app.core.security import utcnow_iso
from app.db.database import Database
from app.gateway.errors import NotFoundError
from app.repositories import auth_repo


def _org_name_of(user: dict, by_id: dict, orgs: dict) -> Optional[str]:
    """An Admin's own organization, otherwise that of whoever they (ultimately) report to."""
    cur, hops = user, 0
    while cur and hops < 20:
        if cur.get("organization_id"):
            return orgs.get(cur["organization_id"])
        cur = by_id.get(cur.get("manager_id"))
        hops += 1
    return None


def idle_timeout_for(db: Database, user: dict) -> Optional[int]:
    """Minutes of inactivity after which this person is signed out: their organization's Org Settings value
    (an Admin's own organization, otherwise that of whoever they report to). None = never; the superuser has none."""
    if user.get("is_superuser"):
        return None
    by_id = {u["id"]: u for u in db.fetch_all("SELECT id, manager_id, organization_id FROM users")}
    cur, hops = user, 0
    while cur and hops < 20:
        if cur.get("organization_id"):
            row = db.fetch_one("SELECT idle_timeout_minutes AS m FROM organization_settings WHERE organization_id = ?", (cur["organization_id"],))
            return (row or {}).get("m") or None
        cur = by_id.get(cur.get("manager_id"))
        hops += 1
    return None


def list_sessions(db: Database, *, search: str = "") -> list[dict]:
    rows = db.fetch_all(
        """
        SELECT t.id, t.user_id, t.created_at, t.expires_at
        FROM refresh_tokens t
        WHERE t.revoked = 0 AND t.expires_at > ?
        ORDER BY t.created_at DESC
        """,
        (utcnow_iso(),),
    )
    users = {u["id"]: u for u in db.fetch_all("SELECT id, full_name, email, role, is_active, is_superuser, manager_id, organization_id FROM users")}
    orgs = {o["id"]: o["name"] for o in db.fetch_all("SELECT id, name FROM organizations")}
    q = search.strip().lower()
    out = []
    for r in rows:
        u = users.get(r["user_id"])
        if not u:
            continue
        if q and q not in (u["full_name"] or "").lower() and q not in (u["email"] or "").lower():
            continue
        out.append({
            "id": r["id"], "user_id": u["id"], "full_name": u["full_name"], "email": u["email"],
            "role": "superuser" if u.get("is_superuser") else u["role"],
            "is_active": bool(u.get("is_active", 1)),
            "organization": _org_name_of(u, users, orgs),
            "signed_in_at": r["created_at"], "expires_at": r["expires_at"],
        })
    return out


def revoke_session(db: Database, session_id: str) -> None:
    row = db.fetch_one("SELECT id, session_id FROM refresh_tokens WHERE id = ? AND revoked = 0", (session_id,))
    if not row:
        raise NotFoundError("That session is no longer active.")
    auth_repo.revoke_session(db, row.get("session_id") or row["id"])
    db.execute_write("UPDATE refresh_tokens SET revoked = 1 WHERE id = ?", (row["id"],))


def revoke_user_sessions(db: Database, user_id: str) -> int:
    n = db.fetch_one("SELECT COUNT(*) AS n FROM refresh_tokens WHERE user_id = ? AND revoked = 0 AND expires_at > ?", (user_id, utcnow_iso()))["n"]
    auth_repo.revoke_all_refresh_tokens_for_user(db, user_id)
    return int(n)

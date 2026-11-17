"""Shared generator for org-prefixed codes: PRJ-ABC-0001, POS-ABC-0001, ASN-ABC-0001.

Without an organization code the plain PRJ-0001 / POS-0001 / ASN-0001 form is used. The number is one past the
highest already used under the same prefix."""
from typing import Optional

from app.db.database import Database


def org_code(db: Database, organization_id: Optional[str]) -> str:
    org = db.fetch_one("SELECT code FROM organizations WHERE id = ?", (organization_id,)) if organization_id else None
    return ((org or {}).get("code") or "").strip()


def prefix_for(db: Database, base: str, organization_id: Optional[str]) -> str:
    code = org_code(db, organization_id)
    return f"{base}{code}-" if code else base


def next_code(db: Database, table: str, column: str, base: str, organization_id: Optional[str]) -> str:
    # table/column are fixed literals from the callers, never user input.
    prefix = prefix_for(db, base, organization_id)
    top = 0
    for r in db.fetch_all(f"SELECT {column} AS c FROM {table} WHERE {column} LIKE ?", (prefix + "%",)):
        tail = (r["c"] or "")[len(prefix):]
        if tail.isdigit():
            top = max(top, int(tail))
    return f"{prefix}{top + 1:04d}"

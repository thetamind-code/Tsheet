"""Organization scoping for admins.

  * the superuser sees every organization's data,
  * an admin tied to an organization sees only that organization's data,
  * an admin not tied to any organization yet sees none (never everything).

Managers and employees are not handled here: they are already limited by their own
hierarchy / project membership. Only plain admins are scoped by organization.
"""
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ForbiddenError, NotFoundError

NO_ORG = "__no_org__"  # matches no real organization id
_DENIED = "You can only access data of your own organization."


def scope_of(user: dict) -> Optional[str]:
    """None = unrestricted. Otherwise the organization id the user is limited to."""
    if user["role"] != "admin" or user.get("is_superuser"):
        return None
    return user.get("organization_id") or NO_ORG


def ensure_org(user: dict, organization_id: Optional[str]) -> None:
    scope = scope_of(user)
    if scope is not None and organization_id != scope:
        raise ForbiddenError(_DENIED)


def ensure_project(user: dict, project: dict) -> None:
    ensure_org(user, project.get("organization_id"))


def _memberships(db: Database) -> dict[str, set[str]]:
    """user id -> organizations they belong to. Direct links: tied to it (admins), managing / member of /
    assigned to one of its projects. Anyone with no direct link inherits the organization of whoever they
    report to (any depth), so an employee under an Org01 manager is Org01's even before joining a project."""
    rows = db.fetch_all(
        """
        SELECT id AS user_id, organization_id AS org_id FROM users WHERE organization_id IS NOT NULL
        UNION SELECT manager_id, organization_id FROM projects WHERE organization_id IS NOT NULL AND manager_id IS NOT NULL
        UNION SELECT pm.user_id, p.organization_id FROM project_members pm JOIN projects p ON p.id = pm.project_id
              WHERE p.organization_id IS NOT NULL
        UNION SELECT a.user_id, p.organization_id FROM project_assignments a JOIN projects p ON p.id = a.project_id
              WHERE p.organization_id IS NOT NULL
        """
    )
    orgs: dict[str, set[str]] = {}
    for r in rows:
        orgs.setdefault(r["user_id"], set()).add(r["org_id"])
    boss_of = {u["id"]: u["manager_id"] for u in db.fetch_all("SELECT id, manager_id FROM users") if u["manager_id"]}
    for _ in range(50):  # propagate down the reports-to chain until nothing changes
        changed = False
        for uid, boss in boss_of.items():
            if uid not in orgs and boss in orgs:
                orgs[uid] = set(orgs[boss])
                changed = True
        if not changed:
            break
    return orgs


def org_user_ids(db: Database, organization_id: str) -> set[str]:
    """Users who belong to the organization."""
    return {uid for uid, o in _memberships(db).items() if organization_id in o}


def unaffiliated_user_ids(db: Database) -> set[str]:
    """Non-superuser users with no organization at all: visible to org admins so they can be onboarded."""
    orgs = _memberships(db)
    rows = db.fetch_all("SELECT id FROM users WHERE is_superuser = 0")
    return {r["id"] for r in rows if r["id"] not in orgs}


def visible_user_ids(db: Database, user: dict) -> Optional[set[str]]:
    """None = everyone. Otherwise the ids an org admin may see."""
    scope = scope_of(user)
    if scope is None:
        return None
    orgs = _memberships(db)
    rows = db.fetch_all("SELECT id FROM users WHERE is_superuser = 0")
    own = {uid for uid, o in orgs.items() if scope in o}
    free = {r["id"] for r in rows if r["id"] not in orgs}
    return own | free | {user["id"]}


def allowed_orgs(db: Database, user: dict) -> Optional[set[str]]:
    """Organizations whose master data (bill codes, project roles) this user may see. None = all (superuser)."""
    if user["role"] == "admin" and user.get("is_superuser"):
        return None
    if user["role"] == "admin":
        return {user["organization_id"]} if user.get("organization_id") else set()
    return set(_memberships(db).get(user["id"], set()))


def row_allowed(row: Optional[dict], allowed: Optional[set[str]]) -> bool:
    """A row with no organization yet is the superuser's to assign; everyone else needs a match."""
    if allowed is None:
        return True
    return bool(row) and row.get("organization_id") in allowed


def stamp_org(user: dict, requested: Optional[str] = None) -> Optional[str]:
    """Organization a newly created bill code / role gets: the org admin's own; the superuser's pick (or none)."""
    if user["role"] == "admin" and not user.get("is_superuser"):
        if not user.get("organization_id"):
            raise ForbiddenError("You aren't tied to an organization yet; ask the superuser to assign you one.")
        return user["organization_id"]
    return requested or None


def ensure_user(db: Database, actor: dict, target_id: str) -> None:
    visible = visible_user_ids(db, actor)
    if visible is not None and target_id not in visible:
        raise NotFoundError("User not found.")


def home_org(db: Database, user: dict) -> Optional[str]:
    """The organization whose settings (holidays, currency) apply to this person: the one they're tied to, else
    the first they belong to through projects / their reports-to chain. None for the superuser and unaffiliated people."""
    if user.get("organization_id"):
        return user["organization_id"]
    orgs = _memberships(db).get(user["id"])
    return sorted(orgs)[0] if orgs else None


def acting_org(db: Database, user: dict) -> Optional[str]:
    """Organization that things this person creates belong to. A plain admin: their own. A manager: the one they
    belong to (through projects or their reports-to chain). Raises when they have none. Superuser: None (their pick)."""
    if user["role"] == "admin" and user.get("is_superuser"):
        return None
    org = user.get("organization_id") if user["role"] == "admin" else None
    org = org or home_org(db, user)
    if not org:
        raise ForbiddenError("You aren't part of an organization yet; ask your admin to add you to one.")
    return org

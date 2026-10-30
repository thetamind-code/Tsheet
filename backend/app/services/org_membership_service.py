"""One organization per admin / manager.

An Admin belongs to the one organization they are tied to (users.organization_id). A Manager
belongs to the organization(s) of the projects they manage. These rules keep the organizations
separate:
  * an Admin already tied to an organization can't be tied to another one (clear it first),
  * a project in organization X can't be managed by an Admin tied to another organization, or by a
    Manager who already manages projects in another organization,
  * an Admin / Manager can't report to someone who belongs to a different organization.
Employees are not restricted. A person with no organization yet can join any one.
"""
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ConflictError
from app.repositories import organization_repo


def _org_name(db: Database, org_id: str) -> str:
    org = organization_repo.get_organization(db, org_id)
    return org["name"] if org else "another organization"


def managed_orgs(db: Database, user_id: str, *, exclude_project_id: Optional[str] = None) -> set[str]:
    """Organizations of the projects this person manages."""
    sql = "SELECT DISTINCT organization_id FROM projects WHERE manager_id = ? AND organization_id IS NOT NULL"
    params: list = [user_id]
    if exclude_project_id:
        sql += " AND id <> ?"
        params.append(exclude_project_id)
    return {r["organization_id"] for r in db.fetch_all(sql, tuple(params))}


def orgs_of(db: Database, user: dict) -> set[str]:
    """The organization(s) an admin / manager belongs to (empty = none yet). Employees: always empty."""
    if user["role"] == "admin":
        return {user["organization_id"]} if user.get("organization_id") else set()
    if user["role"] == "manager":
        return managed_orgs(db, user["id"])
    return set()


def check_can_manage_project_in(db: Database, manager: Optional[dict], org_id: Optional[str], *, project_id: Optional[str] = None) -> None:
    """Raises when `manager` already belongs to a different organization than the project's."""
    if not manager or not org_id or manager["role"] not in ("manager", "admin") or manager.get("is_superuser"):
        return
    if manager["role"] == "admin":
        own = manager.get("organization_id")
        if own and own != org_id:
            raise ConflictError(
                f"{manager['full_name']} is an admin of {_org_name(db, own)} and can't manage a project in {_org_name(db, org_id)}."
            )
        return
    others = managed_orgs(db, manager["id"], exclude_project_id=project_id) - {org_id}
    if others:
        raise ConflictError(
            f"{manager['full_name']} already manages projects in {_org_name(db, sorted(others)[0])} and can't also manage "
            f"a project in {_org_name(db, org_id)}. A manager belongs to one organization."
        )


def check_admin_org_change(db: Database, admin: dict, new_org_id: Optional[str]) -> None:
    """An admin tied to one organization can't be moved straight to another one."""
    current = admin.get("organization_id")
    if new_org_id and current and current != new_org_id:
        raise ConflictError(
            f"{admin['full_name']} is already the admin of {_org_name(db, current)}. "
            "An admin belongs to one organization; remove that link first."
        )


def check_reporting_line(db: Database, target: dict, boss: dict) -> None:
    """Admins / managers can't report across organizations."""
    if target["role"] not in ("manager", "admin"):
        return
    mine, theirs = orgs_of(db, target), orgs_of(db, boss)
    if mine and theirs and not (mine & theirs):
        raise ConflictError(
            f"{target['full_name']} belongs to {_org_name(db, sorted(mine)[0])} and can't report to "
            f"{boss['full_name']} of {_org_name(db, sorted(theirs)[0])}."
        )

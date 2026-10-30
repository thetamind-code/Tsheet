"""Leave Calendar use cases. Raises plain exceptions; the router turns them into HTTP errors."""
from datetime import date

from app.db.database import Database
from app.gateway.errors import ForbiddenError  # noqa: F401
from app.repositories import user_repo
from app.services import notification_service, org_scope
from app.core.leave_config import LEAVE_TYPES
from app.models.leave import (
    BalanceItem, ImportPreview, ImportResult, LeaveIn, LeaveOut, LeaveRequestOut,
)
from app.repositories import leave_repository as repo
from app.services import leave_import
from app.services.leave_import import ImportFileError  # noqa: F401  (re-exported for the router)
from app.services.leave_rules import days_in_year, ranges_conflict, working_days


class LeaveError(Exception):
    pass


class NoWorkingDays(LeaveError):
    pass


class LeaveConflict(LeaveError):
    pass


class LeaveNotFound(LeaveError):
    pass


class LeaveForbidden(LeaveError):
    pass


def _boss_map(db: Database) -> dict:
    return {r["id"]: r["manager_id"] for r in db.fetch_all("SELECT id, manager_id FROM users")}


def _chain_above(managers: dict, user_id: str) -> list[str]:
    chain, seen, boss = [], {user_id}, managers.get(user_id)
    while boss and boss not in seen:
        chain.append(boss)
        seen.add(boss)
        boss = managers.get(boss)
    return chain


def _is_super(u: dict) -> bool:
    return u["role"] == "admin" and bool(u.get("is_superuser"))


def _can_decide(db: Database, approver: dict, applicant_id: str, managers: dict | None = None,
                visible: set | None = None) -> bool:
    """Superuser: anyone. Org admin: people of their organization. Manager: anyone below them. Never your own."""
    if applicant_id == approver["id"]:
        return False
    if _is_super(approver):
        return True
    if approver["role"] == "admin":
        ids = visible if visible is not None else org_scope.visible_user_ids(db, approver)
        return ids is None or applicant_id in ids
    if approver["role"] == "manager":
        return approver["id"] in _chain_above(managers or _boss_map(db), applicant_id)
    return False


def list_leaves(db: Database, user_id: str, from_date: date, to_date: date) -> list[LeaveOut]:
    return repo.list_between(db, user_id, from_date, to_date)


def create_leave(db: Database, user_id: str, org_id: str | None, body: LeaveIn) -> LeaveOut:
    days = working_days(body.from_date, body.to_date, body.day_part)
    if days == 0:
        raise NoWorkingDays("This range has no working days")
    for e in repo.list_between(db, user_id, body.from_date, body.to_date, live_only=True):
        if ranges_conflict(body.from_date, body.to_date, body.day_part, e.from_date, e.to_date, e.day_part):
            raise LeaveConflict(
                f"Overlaps your {LEAVE_TYPES[e.leave_type]['label'].lower()} on {e.from_date} to {e.to_date}"
            )
    requester = user_repo.get_by_id(db, user_id)
    auto = bool(requester) and _is_super(requester)  # nobody above the superuser to ask
    new_id = repo.insert(db, user_id, org_id, body.leave_type, body.from_date, body.to_date,
                         body.day_part, days, body.reason, "manual", "approved" if auto else "pending")
    db.commit()
    if not auto:
        _notify_approvers(db, requester, body.from_date, body.to_date, days)
    return repo.get(db, new_id)


def _notify_approvers(db: Database, requester: dict | None, from_date, to_date, days: float, count: int = 1) -> None:
    if not requester:
        return
    msg = (f"{requester['full_name']} requested leave ({days:g} day{'s' if days != 1 else ''}, "
           f"{from_date} to {to_date}) for your approval." if count == 1 else
           f"{requester['full_name']} requested {count} leaves ({days:g} days) for your approval.")
    if requester.get("manager_id"):
        notification_service.notify(db, "leave_requested", requester["manager_id"], msg)
    elif requester.get("organization_id"):
        for a in db.fetch_all("SELECT id FROM users WHERE role = 'admin' AND is_superuser = 0 AND organization_id = ?",
                              (requester["organization_id"],)):
            notification_service.notify(db, "leave_requested", a["id"], msg)
    db.commit()


def delete_leave(db: Database, user_id: str, leave_id: str) -> None:
    if not repo.delete(db, leave_id, user_id):
        raise LeaveNotFound("Leave not found")
    db.commit()


def get_balance(db: Database, user_id: str, year: int) -> list[BalanceItem]:
    used = {k: 0.0 for k in LEAVE_TYPES}
    for l in repo.list_for_year(db, user_id, year):
        used[l.leave_type] += days_in_year(l.from_date, l.to_date, l.day_part, year)
    return [BalanceItem(leave_type=k, label=v["label"], used=used[k], quota=v["quota"])
            for k, v in LEAVE_TYPES.items()]


def preview_import(db: Database, user_id: str, data: bytes) -> ImportPreview:
    rows = leave_import.parse_leave_workbook(data, repo.list_all(db, user_id))
    ok = [r for r in rows if not r.error]
    return ImportPreview(rows=rows, ready=len(ok), problems=len(rows) - len(ok), days=sum(r.days or 0 for r in ok))


def commit_import(db: Database, user_id: str, org_id: str | None, data: bytes) -> ImportResult:
    """Validates again on the server and saves valid rows only, so the client is never trusted."""
    rows = leave_import.parse_leave_workbook(data, repo.list_all(db, user_id))
    ok = [r for r in rows if not r.error]
    requester = user_repo.get_by_id(db, user_id)
    status = "approved" if requester and _is_super(requester) else "pending"
    repo.insert_many(db, user_id, org_id, [r.model_dump() for r in ok], "import", status)
    db.commit()
    if ok and status == "pending":
        _notify_approvers(db, requester, min(r.from_date for r in ok), max(r.to_date for r in ok),
                          sum(r.days or 0 for r in ok), count=len(ok))
    return ImportResult(imported=len(ok), skipped=len(rows) - len(ok), days=sum(r.days or 0 for r in ok))


def template_file() -> bytes:
    return leave_import.build_template()


# ---- approvals -------------------------------------------------------------------------------------

def _scope_ids(db: Database, approver: dict) -> set | None:
    """Whose leave this approver may see. None = everyone (superuser)."""
    if _is_super(approver):
        return None
    if approver["role"] == "admin":
        ids = org_scope.visible_user_ids(db, approver)
        return None if ids is None else ids - {approver["id"]}
    managers = _boss_map(db)
    return {uid for uid in managers if approver["id"] in _chain_above(managers, uid)}


def list_requests(db: Database, approver: dict, status: str | None) -> list[LeaveRequestOut]:
    if approver["role"] not in ("manager", "admin"):
        raise LeaveForbidden("Only managers and admins can review leave.")
    managers = _boss_map(db)
    visible = None if approver["role"] != "admin" or _is_super(approver) else org_scope.visible_user_ids(db, approver)
    out = []
    for r in repo.list_requests(db, status, _scope_ids(db, approver)):
        out.append(LeaveRequestOut(
            **repo._out(r).model_dump(), user_id=r["user_id"], user_name=r["user_name"], user_email=r["user_email"],
            organization_name=r["organization_name"],
            can_decide=r["status"] == "pending" and _can_decide(db, approver, r["user_id"], managers, visible)))
    return out


def decide(db: Database, approver: dict, leave_id: str, approve: bool, note: str | None) -> LeaveOut:
    row = repo.get_row(db, leave_id)
    if not row:
        raise LeaveNotFound("Leave not found")
    if not _can_decide(db, approver, row["user_id"]):
        raise LeaveForbidden("You can't review this leave request.")
    if row["status"] != "pending":
        raise LeaveConflict(f"This request is already {row['status']}.")
    note = (note or "").strip() or None
    repo.set_status(db, leave_id, "approved" if approve else "rejected", approver["id"], note)
    db.commit()
    leave = repo.get(db, leave_id)
    verb = "approved" if approve else "rejected"
    msg = (f"Your leave ({leave.from_date} to {leave.to_date}) was {verb} by {approver['full_name']}."
           + (f" Note: {note}" if note else ""))
    notification_service.notify(db, "leave_decided", row["user_id"], msg)
    db.commit()
    return leave


def pending_count(db: Database, approver: dict) -> int:
    return sum(1 for r in list_requests(db, approver, "pending") if r.can_decide)


def list_team(db: Database, viewer: dict, from_date: date, to_date: date) -> list[LeaveRequestOut]:
    """Team calendar: approved and pending leave of everyone the viewer oversees, plus their own.
    Manager = their reports (any depth); org admin = their organization; superuser = everyone."""
    if viewer["role"] not in ("manager", "admin"):
        raise LeaveForbidden("Only managers and admins can see the team calendar.")
    ids = _scope_ids(db, viewer)
    if ids is not None:
        ids = ids | {viewer["id"]}
    out = []
    for r in repo.list_requests(db, None, ids, from_date, to_date, ("approved", "pending")):
        out.append(LeaveRequestOut(
            **repo._out(r).model_dump(), user_id=r["user_id"], user_name=r["user_name"], user_email=r["user_email"],
            organization_name=r["organization_name"], can_decide=False))
    return out

"""Sample data for a new free trial, so the first login isn't an empty product.

Every approved trial (when "sample data" is on in the trial settings) gets, inside its own organization:

  * 1 project            - "Sample Project", managed by the sample manager
  * 2 positions          - Project Manager (Manager access) and Consultant (Employee access)
  * 2 bill codes         - one per position, each mapped to it on the project with a rate
  * 1 manager user       - "Sample Manager"
  * 1 employee user      - "Sample Employee", reporting to the manager
  * 2 project assignments - the manager on the Project Manager position, the employee on Consultant
  * 2 tasks              - one owned by the manager, one by the employee

To change what a trial starts with, edit the TEMPLATE block below.

Written as plain SQL that only fills the columns the deployed tables have, so it keeps working as the schema grows.
If anything goes wrong everything it created is removed again and the trial is still approved (see `seed`).
"""
import logging
from datetime import date, timedelta
from typing import Optional

from app.core.default_password import DEFAULT_USER_PASSWORD
from app.core.security import hash_password, new_uuid, utcnow_iso
from app.db.database import Database
from app.repositories import user_repo

logger = logging.getLogger(__name__)

# ----------------------------------- TEMPLATE -----------------------------------
PROJECT_NAME = "Sample Project"
PROJECT_CLIENT = "Sample Client"
BILL_HOURS_PER_DAY = 8
LOOKBACK_DAYS = 7        # assignments/project start this long ago, so hours can be logged for this week straight away
PROJECT_LENGTH_DAYS = 365

MANAGER_NAME = "Sample Manager"
EMPLOYEE_NAME = "Sample Employee"

# position name, description, access level
MANAGER_POSITION = ("Project Manager", "Leads the project and approves the team's timesheets.", "manager")
EMPLOYEE_POSITION = ("Consultant", "Delivers the project work.", "employee")
# bill code prefix, description, hourly rate
MANAGER_BILL_CODE = ("MGMT", "Project management", 100.0)
EMPLOYEE_BILL_CODE = ("CONS", "Consulting", 60.0)

# task name, description, status, days until due, estimated hours
MANAGER_TASK = ("Plan the project kickoff", "Agree scope, timeline and who does what.", "in_progress", 7, 8.0)
EMPLOYEE_TASK = ("Prepare the first deliverable", "Draft the first piece of work for review.", "todo", 14, 16.0)
# --------------------------------------------------------------------------------

SEATS_NEEDED = 3  # the trial's admin + the sample manager + the sample employee


class SampleDataError(Exception):
    pass


def _columns(db: Database, table: str) -> set[str]:
    cur = db.execute(f"SELECT * FROM {table} WHERE 1 = 0")
    return {d[0] for d in cur.description}


def _insert(db: Database, table: str, fields: dict) -> None:
    """INSERT that leaves out fields the deployed table doesn't have."""
    cols = _columns(db, table)
    use = {k: v for k, v in fields.items() if k in cols}
    db.execute_write(
        f"INSERT INTO {table} ({', '.join(use)}) VALUES ({', '.join('?' for _ in use)})", tuple(use.values()),
    )


def _exists(db: Database, table: str, column: str, value: str) -> bool:
    return db.fetch_one(f"SELECT 1 AS x FROM {table} WHERE LOWER({column}) = LOWER(?)", (value,)) is not None


def _free(db: Database, table: str, column: str, value: str, tag: str) -> str:
    """`value`, or `value (TAG)`, or `value (TAG 2)`... - the first one nobody has taken (names/codes are unique across the app)."""
    candidate, n = value, 1
    while _exists(db, table, column, candidate):
        n += 1
        candidate = f"{value} ({tag})" if n == 2 else f"{value} ({tag} {n - 1})"
    return candidate


def _next_code(db: Database, table: str, column: str, prefix: str, org_id: str, tag: str) -> str:
    """POS-ABC-0001 style codes. Uses the app's own sequence helper when it is there, else builds the same shape."""
    try:
        from app.repositories import code_seq  # type: ignore
        code = code_seq.next_code(db, table, column, prefix, org_id)
        if code:
            return code
    except Exception:  # noqa: BLE001 - older/newer deployments: fall back below
        pass
    n = 1
    while _exists(db, table, column, f"{prefix}{tag}-{n:04d}"):
        n += 1
    return f"{prefix}{tag}-{n:04d}"


def _tag(org: dict) -> str:
    code = (org.get("code") or "").strip().upper()
    if code:
        return code
    letters = "".join(ch for ch in (org.get("name") or "") if ch.isalnum()).upper()[:4] or "ORG"
    return f"{letters}{str(org['id']).replace('-', '')[:3].upper()}"


def _plus_address(db: Database, email: str, label: str) -> str:
    """you+manager@company.com - lands in the same inbox as the trial owner's, so they can set its password."""
    local, _, domain = email.partition("@")
    candidate, n = f"{local}+{label}@{domain}", 1
    while user_repo.get_by_email_ci(db, candidate):
        n += 1
        candidate = f"{local}+{label}{n}@{domain}"
    return candidate


def seed(db: Database, *, org: dict, admin: dict, code_id: str) -> dict:
    """Creates the sample data. Returns {"manager_email", "employee_email"}. Raises SampleDataError after undoing it
    all if any step fails."""
    created: dict = {"users": [], "org_id": org["id"]}
    try:
        return _seed(db, org=org, admin=admin, code_id=code_id, created=created)
    except Exception as e:  # noqa: BLE001
        logger.exception("Sample data for trial organization %s failed; removing what was created.", org.get("id"))
        _undo(db, created)
        raise SampleDataError(str(e)) from e


def _seed(db: Database, *, org: dict, admin: dict, code_id: str, created: dict) -> dict:
    org_id, tag, now = org["id"], _tag(org), utcnow_iso()
    today = date.today()
    start, end = today - timedelta(days=LOOKBACK_DAYS), today + timedelta(days=PROJECT_LENGTH_DAYS)
    asg_end = end - timedelta(days=1)  # an assignment has to finish before its project does

    # --- positions -------------------------------------------------------------------------------------------
    role_ids = {}
    for key, (name, desc, access) in (("manager", MANAGER_POSITION), ("employee", EMPLOYEE_POSITION)):
        rid = new_uuid()
        _insert(db, "roles", {
            "id": rid, "name": _free(db, "roles", "name", name, tag), "description": desc, "base_role": access,
            "position_code": _next_code(db, "roles", "position_code", "POS-", org_id, tag),
            "organization_id": org_id, "created_by": admin["id"], "created_at": now, "updated_at": now,
        })
        role_ids[key] = rid

    # --- users: manager, and an employee who reports to them --------------------------------------------------
    manager = user_repo.create_user(
        db, email=_plus_address(db, admin["email"], "manager"), full_name=MANAGER_NAME, role="manager",
        hashed_password=hash_password(DEFAULT_USER_PASSWORD), auth_provider="local",
    )
    created["users"].append(manager["id"])
    employee = user_repo.create_user(
        db, email=_plus_address(db, admin["email"], "employee"), full_name=EMPLOYEE_NAME, role="employee",
        hashed_password=hash_password(DEFAULT_USER_PASSWORD), auth_provider="local", manager_id=manager["id"],
    )
    created["users"].append(employee["id"])
    user_repo.update_user(db, manager["id"], {"organization_id": org_id, "role_id": role_ids["manager"]})
    user_repo.update_user(db, employee["id"], {"organization_id": org_id, "role_id": role_ids["employee"], "manager_id": manager["id"]})
    for u in (manager, employee):  # seats on the trial's licence, so they can sign in
        db.execute_write(
            "INSERT INTO license_code_assignments (id, code_id, user_id, assigned_at) VALUES (?, ?, ?, ?)",
            (new_uuid(), code_id, u["id"], now),
        )

    # --- bill codes ------------------------------------------------------------------------------------------
    bill_ids = {}
    for key, (prefix, desc, _rate) in (("manager", MANAGER_BILL_CODE), ("employee", EMPLOYEE_BILL_CODE)):
        bid = new_uuid()
        _insert(db, "bill_codes", {
            "id": bid, "code": _free(db, "bill_codes", "code", f"{prefix}-{tag}", "x"), "description": desc,
            "is_active": 1, "bill_type": "billable", "organization_id": org_id, "created_by": admin["id"],
            "created_at": now, "updated_at": now,
        })
        bill_ids[key] = bid
    rates = {"manager": MANAGER_BILL_CODE[2], "employee": EMPLOYEE_BILL_CODE[2]}

    # --- project, with the bill codes mapped to the positions ---------------------------------------------------
    project_id = new_uuid()
    _insert(db, "projects", {
        "id": project_id, "project_code": _next_code(db, "projects", "project_code", "PRJ-", org_id, tag),
        "name": _free(db, "projects", "name", PROJECT_NAME, tag), "client_name": PROJECT_CLIENT, "organization_id": org_id,
        "manager_id": manager["id"], "status": "active", "start_date": start.isoformat(), "end_date": end.isoformat(),
        "bill_hours": BILL_HOURS_PER_DAY, "created_at": now, "updated_at": now,
    })
    for key in ("manager", "employee"):
        _insert(db, "project_bill_codes", {
            "id": new_uuid(), "project_id": project_id, "bill_code_id": bill_ids[key], "bill_rate": rates[key],
            "role_id": role_ids[key], "created_at": now, "updated_at": now,
        })

    # --- assignments (with the position's bill code and rate), and project membership ------------------------------
    for key, user in (("manager", manager), ("employee", employee)):
        _insert(db, "project_assignments", {
            "id": new_uuid(), "assignment_code": _next_code(db, "project_assignments", "assignment_code", "ASN-", org_id, tag),
            "project_id": project_id, "user_id": user["id"], "role_id": role_ids[key], "bill_code_id": bill_ids[key],
            "bill_rate": rates[key], "start_date": start.isoformat(), "end_date": asg_end.isoformat(),
            "created_at": now, "updated_at": now,
        })
        if _try_columns(db, "project_members"):
            _insert(db, "project_members", {"id": new_uuid(), "project_id": project_id, "user_id": user["id"], "created_at": now})

    # --- tasks: one for the manager, one for the employee --------------------------------------------------------
    for owner, (name, desc, status, due_in, hours) in ((manager, MANAGER_TASK), (employee, EMPLOYEE_TASK)):
        _insert(db, "project_tasks", {
            "id": new_uuid(), "project_id": project_id, "name": name, "description": desc, "is_milestone": 0,
            "status": status, "owner_id": owner["id"], "start_date": today.isoformat(),
            "due_date": (today + timedelta(days=due_in)).isoformat(), "estimated_hours": hours,
            "created_by": admin["id"], "created_at": now, "updated_at": now,
        })
    created["project_id"] = project_id
    return {"manager_email": manager["email"], "employee_email": employee["email"], "project_name": PROJECT_NAME}


def _try_columns(db: Database, table: str) -> bool:
    try:
        _columns(db, table)
        return True
    except Exception:  # noqa: BLE001
        return False


def _undo(db: Database, created: dict) -> None:
    """Removes whatever `_seed` managed to create (children first). Every step is attempted on its own."""
    org_id, users = created.get("org_id"), created.get("users", [])

    def run(sql: str, params: tuple = ()) -> None:
        try:
            db.execute_write(sql, params)
        except Exception:  # noqa: BLE001
            logger.warning("Sample-data clean-up step failed: %s", sql.split(" WHERE")[0], exc_info=True)

    if org_id:
        for pid in [r["id"] for r in db.fetch_all("SELECT id FROM projects WHERE organization_id = ?", (org_id,))]:
            for table in ("project_tasks", "project_assignments", "project_members", "project_bill_codes"):
                run(f"DELETE FROM {table} WHERE project_id = ?", (pid,))
            run("DELETE FROM projects WHERE id = ?", (pid,))
        run("DELETE FROM bill_codes WHERE organization_id = ?", (org_id,))
    for uid in reversed(users):  # the employee first: they point at the manager
        run("DELETE FROM license_code_assignments WHERE user_id = ?", (uid,))
        run("DELETE FROM users WHERE id = ?", (uid,))
    if org_id:
        run("DELETE FROM roles WHERE organization_id = ?", (org_id,))

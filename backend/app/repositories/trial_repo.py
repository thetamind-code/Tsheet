"""Raw SQL for free-trial requests (`trial_requests`) and their settings (`trial_settings`).

Both tables are created on first use (CREATE TABLE IF NOT EXISTS), so there is nothing to migrate.
"""
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

_ready = False

_SQLITE = [
    """CREATE TABLE IF NOT EXISTS trial_requests (
        id TEXT PRIMARY KEY, full_name TEXT NOT NULL, email TEXT NOT NULL, company TEXT NOT NULL,
        phone TEXT, team_size INTEGER NOT NULL DEFAULT 1, message TEXT, status TEXT NOT NULL DEFAULT 'pending',
        requested_ip TEXT, requested_at TEXT NOT NULL, decided_at TEXT, decided_by TEXT, reject_reason TEXT,
        trial_days INTEGER, seats INTEGER, expires_on TEXT, organization_id TEXT, user_id TEXT, code_id TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_trial_requests_status ON trial_requests (status, requested_at)",
    "CREATE INDEX IF NOT EXISTS idx_trial_requests_email ON trial_requests (email)",
    """CREATE TABLE IF NOT EXISTS trial_settings (
        id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, allowed_days TEXT NOT NULL,
        default_days INTEGER NOT NULL, plan_key TEXT, default_seats INTEGER NOT NULL, max_seats INTEGER NOT NULL,
        sample_data INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL)""",
]

_MYSQL = [
    """CREATE TABLE IF NOT EXISTS trial_requests (
        id VARCHAR(36) NOT NULL, full_name VARCHAR(120) NOT NULL, email VARCHAR(255) NOT NULL,
        company VARCHAR(120) NOT NULL, phone VARCHAR(40) NULL, team_size INT NOT NULL DEFAULT 1,
        message VARCHAR(500) NULL, status VARCHAR(16) NOT NULL DEFAULT 'pending', requested_ip VARCHAR(64) NULL,
        requested_at DATETIME(6) NOT NULL, decided_at DATETIME(6) NULL, decided_by VARCHAR(36) NULL,
        reject_reason VARCHAR(300) NULL, trial_days INT NULL, seats INT NULL, expires_on DATE NULL,
        organization_id VARCHAR(36) NULL, user_id VARCHAR(36) NULL, code_id VARCHAR(36) NULL,
        PRIMARY KEY (id), KEY idx_trial_requests_status (status, requested_at), KEY idx_trial_requests_email (email)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS trial_settings (
        id INT NOT NULL, enabled TINYINT(1) NOT NULL DEFAULT 1, allowed_days VARCHAR(100) NOT NULL,
        default_days INT NOT NULL, plan_key VARCHAR(50) NULL, default_seats INT NOT NULL, max_seats INT NOT NULL,
        sample_data TINYINT(1) NOT NULL DEFAULT 1, updated_at DATETIME(6) NOT NULL, PRIMARY KEY (id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
]


def ensure_tables(db: Database) -> None:
    global _ready
    if _ready:
        return
    for ddl in (_MYSQL if db.engine == "mysql" else _SQLITE):
        db.execute(ddl)
    # Tables created before the sample-data option existed get the new column.
    if "sample_data" not in _columns(db, "trial_settings"):
        db.execute("ALTER TABLE trial_settings ADD COLUMN sample_data " + ("TINYINT(1)" if db.engine == "mysql" else "INTEGER") + " NOT NULL DEFAULT 1")
    _ready = True


# ------------------------------- Settings -------------------------------

def get_settings(db: Database) -> Optional[dict]:
    ensure_tables(db)
    return db.fetch_one("SELECT * FROM trial_settings WHERE id = 1")


def save_settings(db: Database, s: dict) -> None:
    ensure_tables(db)
    days = ",".join(str(d) for d in s["allowed_days"])
    values = (int(bool(s["enabled"])), days, s["default_days"], s.get("plan_key"), s["default_seats"], s["max_seats"],
              int(bool(s.get("sample_data", True))), utcnow_iso())
    if get_settings(db):
        db.execute_write(
            "UPDATE trial_settings SET enabled = ?, allowed_days = ?, default_days = ?, plan_key = ?, "
            "default_seats = ?, max_seats = ?, sample_data = ?, updated_at = ? WHERE id = 1",
            values,
        )
    else:
        db.execute_write(
            "INSERT INTO trial_settings (enabled, allowed_days, default_days, plan_key, default_seats, max_seats, sample_data, updated_at, id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
            values,
        )


# ------------------------------- Requests -------------------------------

def create_request(db: Database, *, full_name: str, email: str, company: str, phone: Optional[str],
                   team_size: int, message: Optional[str], ip: Optional[str]) -> dict:
    ensure_tables(db)
    rid = new_uuid()
    db.execute_write(
        "INSERT INTO trial_requests (id, full_name, email, company, phone, team_size, message, status, requested_ip, requested_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
        (rid, full_name, email, company, phone, team_size, message, ip, utcnow_iso()),
    )
    return get_request(db, rid)


_SELECT = """
    SELECT t.*, o.name AS organization_name, u.full_name AS decided_by_name
    FROM trial_requests t
    LEFT JOIN organizations o ON o.id = t.organization_id
    LEFT JOIN users u ON u.id = t.decided_by
"""


def get_request(db: Database, request_id: str) -> Optional[dict]:
    ensure_tables(db)
    return db.fetch_one(_SELECT + " WHERE t.id = ?", (request_id,))


def list_requests(db: Database, status: Optional[str] = None) -> list[dict]:
    ensure_tables(db)
    if status:
        return db.fetch_all(_SELECT + " WHERE t.status = ? ORDER BY t.requested_at DESC", (status,))
    return db.fetch_all(_SELECT + " ORDER BY t.requested_at DESC")


def find_open_for_email(db: Database, email: str) -> Optional[dict]:
    """A pending or approved request for this address (a rejected one doesn't block a new request)."""
    ensure_tables(db)
    return db.fetch_one(
        "SELECT id FROM trial_requests WHERE LOWER(email) = LOWER(?) AND status IN ('pending', 'approved') LIMIT 1",
        (email,),
    )


def count_pending(db: Database) -> int:
    ensure_tables(db)
    row = db.fetch_one("SELECT COUNT(*) AS n FROM trial_requests WHERE status = 'pending'")
    return int(row["n"]) if row else 0


def mark_approved(db: Database, request_id: str, *, decided_by: str, trial_days: int, seats: int, expires_on: str,
                  organization_id: str, user_id: str, code_id: str) -> None:
    db.execute_write(
        "UPDATE trial_requests SET status = 'approved', decided_at = ?, decided_by = ?, trial_days = ?, seats = ?, "
        "expires_on = ?, organization_id = ?, user_id = ?, code_id = ? WHERE id = ?",
        (utcnow_iso(), decided_by, trial_days, seats, expires_on, organization_id, user_id, code_id, request_id),
    )


def mark_rejected(db: Database, request_id: str, *, decided_by: str, reason: Optional[str]) -> None:
    db.execute_write(
        "UPDATE trial_requests SET status = 'rejected', decided_at = ?, decided_by = ?, reject_reason = ? WHERE id = ?",
        (utcnow_iso(), decided_by, reason, request_id),
    )


# --------------------------- The trial's licence ---------------------------

def _columns(db: Database, table: str) -> set[str]:
    cur = db.execute(f"SELECT * FROM {table} WHERE 1 = 0")
    return {d[0] for d in cur.description}


def create_trial_license(db: Database, *, code: str, plan_id: str, seats: int, starts_on: str, expires_on: str,
                         organization_id: str, user_id: str) -> str:
    """Registers the signed trial code and gives `user_id` a seat on it; returns the code's id.

    Written as plain SQL (rather than through licensing_repo) so it keeps working whichever version of the licence
    tables is deployed: when the table has the per-organization columns (organization_id / starts_at / is_enabled) the
    code is tied to the trial's organization and starts today; on an older table those columns are simply left out."""
    cols = _columns(db, "license_activation_codes")
    code_id, now = new_uuid(), utcnow_iso()
    fields = {"id": code_id, "code": code, "plan_id": plan_id, "total_seats": seats, "expires_at": expires_on,
              "created_at": now, "updated_at": now}
    if "organization_id" in cols:
        fields["organization_id"] = organization_id
    if "starts_at" in cols:
        fields["starts_at"] = starts_on
    if "is_enabled" in cols:
        fields["is_enabled"] = 1
    db.execute_write(
        f"INSERT INTO license_activation_codes ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})",
        tuple(fields.values()),
    )
    db.execute_write(
        "INSERT INTO license_code_assignments (id, code_id, user_id, assigned_at) VALUES (?, ?, ?, ?)",
        (new_uuid(), code_id, user_id, now),
    )
    return code_id

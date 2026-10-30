"""
Raw, parameterized SQL for `license_plans` / `license_prices` /
`license_features`.

Same copy-paste-reusability note as the schema comment in schema_sqlite.sql:
this module only touches its own three tables. Nothing here knows what
"Tsheet" or "timesheets" are.
"""
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database


# --------------------------------- Plans ------------------------------------

def list_plans(db: Database) -> list[dict]:
    return db.fetch_all("SELECT * FROM license_plans ORDER BY sort_order, name")


def get_plan(db: Database, plan_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM license_plans WHERE id = ?", (plan_id,))


def get_plan_by_key(db: Database, key: str) -> Optional[dict]:
    # `key` is quoted with backticks because it's a reserved word in MySQL
    # (unquoted, `WHERE key = ?` is a syntax error there). SQLite accepts
    # backtick-quoted identifiers too, as a MySQL-compatibility extension,
    # so this works unmodified on both engines — same as everywhere else in
    # this codebase that writes one query for both via `?` placeholders.
    return db.fetch_one("SELECT * FROM license_plans WHERE `key` = ?", (key,))


def create_plan(db: Database, *, key: str, name: str, sort_order: int) -> dict:
    plan_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO license_plans (id, `key`, name, sort_order, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (plan_id, key, name, sort_order, now, now),
    )
    return get_plan(db, plan_id)


def update_plan(db: Database, plan_id: str, fields: dict) -> Optional[dict]:
    if not fields:
        return get_plan(db, plan_id)
    fields = {**fields, "updated_at": utcnow_iso()}
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    db.execute_write(f"UPDATE license_plans SET {set_clause} WHERE id = ?", list(fields.values()) + [plan_id])
    return get_plan(db, plan_id)


def delete_plan(db: Database, plan_id: str) -> None:
    db.execute_write("DELETE FROM license_plans WHERE id = ?", (plan_id,))


# --------------------------------- Prices -----------------------------------

def list_prices(db: Database, plan_id: str) -> list[dict]:
    return db.fetch_all(
        "SELECT * FROM license_prices WHERE plan_id = ? ORDER BY billing_type", (plan_id,)
    )


def get_price(db: Database, plan_id: str, billing_type: str) -> Optional[dict]:
    return db.fetch_one(
        "SELECT * FROM license_prices WHERE plan_id = ? AND billing_type = ?",
        (plan_id, billing_type),
    )


def upsert_price(
    db: Database,
    *,
    plan_id: str,
    billing_type: str,
    price: float,
    currency: str,
    min_users: Optional[int],
    payment_url: Optional[str],
) -> dict:
    """Full upsert, amount included. Used only by scripts/set_pricing.py —
    see app/models/licensing.py:PriceUpdate for why the API layer can't
    reach this."""
    existing = get_price(db, plan_id, billing_type)
    now = utcnow_iso()
    if existing:
        db.execute_write(
            """
            UPDATE license_prices
            SET price = ?, currency = ?, min_users = ?, payment_url = ?, updated_at = ?
            WHERE id = ?
            """,
            (price, currency, min_users, payment_url, now, existing["id"]),
        )
        return get_price(db, plan_id, billing_type)

    price_id = new_uuid()
    db.execute_write(
        """
        INSERT INTO license_prices (id, plan_id, billing_type, price, currency, min_users, payment_url, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (price_id, plan_id, billing_type, price, currency, min_users, payment_url, now),
    )
    return get_price(db, plan_id, billing_type)


def update_price_meta(
    db: Database,
    *,
    plan_id: str,
    billing_type: str,
    min_users: Optional[int],
    payment_url: Optional[str],
) -> Optional[dict]:
    """Amount-preserving partial update — what the API's PUT price route
    actually calls. Only touches a row that scripts/set_pricing.py already
    created; it does not create one, since it has no price to give it."""
    existing = get_price(db, plan_id, billing_type)
    if not existing:
        return None
    db.execute_write(
        "UPDATE license_prices SET min_users = ?, payment_url = ?, updated_at = ? WHERE id = ?",
        (min_users, payment_url, utcnow_iso(), existing["id"]),
    )
    return get_price(db, plan_id, billing_type)


# ---------------------------------- Orders -----------------------------------

def create_order(
    db: Database,
    *,
    user_id: str,
    plan_id: str,
    billing_type: str,
    amount: float,
    currency: str,
    razorpay_order_id: str,
    seats: int = 1,
    organization_id: Optional[str] = None,
) -> dict:
    order_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO license_orders
            (id, user_id, plan_id, billing_type, amount, currency, razorpay_order_id, seats, organization_id, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'created', ?, ?)
        """,
        (order_id, user_id, plan_id, billing_type, amount, currency, razorpay_order_id, seats, organization_id, now, now),
    )
    return get_order(db, order_id)


def get_order(db: Database, order_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM license_orders WHERE id = ?", (order_id,))


def get_order_by_razorpay_id(db: Database, razorpay_order_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM license_orders WHERE razorpay_order_id = ?", (razorpay_order_id,))


def mark_order_paid(db: Database, order_id: str, *, razorpay_payment_id: str) -> Optional[dict]:
    db.execute_write(
        "UPDATE license_orders SET status = 'paid', razorpay_payment_id = ?, updated_at = ? WHERE id = ?",
        (razorpay_payment_id, utcnow_iso(), order_id),
    )
    return get_order(db, order_id)


def get_latest_paid_order(db: Database, organization_id: Optional[str] = None) -> Optional[dict]:
    """The most recent successfully-paid order: across all organizations (organization_id None) or one's own."""
    sql = "SELECT * FROM license_orders WHERE status = 'paid'"
    params: tuple = ()
    if organization_id is not None:
        sql += " AND organization_id = ?"
        params = (organization_id,)
    return db.fetch_one(sql + " ORDER BY updated_at DESC LIMIT 1", params)


def list_paid_orders(db: Database, organization_id: Optional[str] = None) -> list[dict]:
    """Paid purchases, newest first, with plan, organization and buyer names. organization_id None = all."""
    sql = """
        SELECT o.*, p.name AS plan_name, g.name AS organization_name, u.full_name AS buyer_name
        FROM license_orders o
        JOIN license_plans p ON p.id = o.plan_id
        LEFT JOIN organizations g ON g.id = o.organization_id
        LEFT JOIN users u ON u.id = o.user_id
        WHERE o.status = 'paid'
    """
    params: tuple = ()
    if organization_id is not None:
        sql += " AND o.organization_id = ?"
        params = (organization_id,)
    return db.fetch_all(sql + " ORDER BY o.updated_at DESC", params)


def mark_order_failed(db: Database, order_id: str) -> Optional[dict]:
    db.execute_write(
        "UPDATE license_orders SET status = 'failed', updated_at = ? WHERE id = ?",
        (utcnow_iso(), order_id),
    )
    return get_order(db, order_id)


# ------------------------------ Activation codes -----------------------------

_SELECT_CODE = """
        SELECT c.*, p.name AS plan_name, o.name AS organization_name
        FROM license_activation_codes c
        JOIN license_plans p ON p.id = c.plan_id
        LEFT JOIN organizations o ON o.id = c.organization_id
"""

# A license is ACTIVE when it is switched on, has started, and hasn't passed its last day. Bind (today, today).
ACTIVE = "(c.is_enabled = 1 AND (c.starts_at IS NULL OR c.starts_at <= ?) AND c.expires_at >= ?)"


def create_activation_code(db: Database, *, code: str, plan_id: str, total_seats: int, expires_at: str,
                           organization_id: Optional[str], starts_at: str) -> dict:
    code_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        """
        INSERT INTO license_activation_codes
            (id, code, plan_id, total_seats, expires_at, organization_id, starts_at, is_enabled, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        """,
        (code_id, code, plan_id, total_seats, expires_at, organization_id, starts_at, now, now),
    )
    return get_activation_code(db, code_id)


def get_activation_code(db: Database, code_id: str) -> Optional[dict]:
    return db.fetch_one(_SELECT_CODE + " WHERE c.id = ?", (code_id,))


def get_activation_code_by_value(db: Database, code: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM license_activation_codes WHERE code = ?", (code,))


def list_activation_codes(db: Database, organization_id: Optional[str] = None) -> list[dict]:
    if organization_id:
        return db.fetch_all(_SELECT_CODE + " WHERE c.organization_id = ? ORDER BY c.expires_at DESC, c.created_at DESC", (organization_id,))
    return db.fetch_all(_SELECT_CODE + " ORDER BY o.name, c.expires_at DESC, c.created_at DESC")


def latest_live_license(db: Database, organization_id: str) -> Optional[dict]:
    """The organization's switched-on, not-yet-expired license that ends last (the one a renewal has to follow)."""
    return db.fetch_one(
        _SELECT_CODE + " WHERE c.organization_id = ? AND c.is_enabled = 1 AND c.expires_at >= ? ORDER BY c.expires_at DESC LIMIT 1",
        (organization_id, date.today().isoformat()),
    )


def active_license(db: Database, organization_id: str, exclude_id: Optional[str] = None) -> Optional[dict]:
    today = date.today().isoformat()
    sql = _SELECT_CODE + f" WHERE c.organization_id = ? AND {ACTIVE}"
    params: list = [organization_id, today, today]
    if exclude_id:
        sql += " AND c.id <> ?"
        params.append(exclude_id)
    return db.fetch_one(sql + " LIMIT 1", tuple(params))


def earliest_scheduled(db: Database, organization_id: str, exclude_id: Optional[str] = None) -> Optional[dict]:
    """The next renewal waiting for its start date."""
    sql = _SELECT_CODE + " WHERE c.organization_id = ? AND c.is_enabled = 1 AND c.starts_at > ? AND c.expires_at >= ?"
    today = date.today().isoformat()
    params: list = [organization_id, today, today]
    if exclude_id:
        sql += " AND c.id <> ?"
        params.append(exclude_id)
    return db.fetch_one(sql + " ORDER BY c.starts_at LIMIT 1", tuple(params))


def previous_license(db: Database, organization_id: str, before_id: str) -> Optional[dict]:
    """The license of this organization that most recently ran before `before_id` and has people assigned."""
    return db.fetch_one(
        _SELECT_CODE + " WHERE c.organization_id = ? AND c.id <> ? AND EXISTS "
        "(SELECT 1 FROM license_code_assignments a WHERE a.code_id = c.id) ORDER BY c.expires_at DESC, c.created_at DESC LIMIT 1",
        (organization_id, before_id),
    )


def set_enabled(db: Database, code_id: str, enabled: bool, starts_at: Optional[str] = None) -> None:
    if starts_at:
        db.execute_write("UPDATE license_activation_codes SET is_enabled = ?, starts_at = ?, updated_at = ? WHERE id = ?",
                         (1 if enabled else 0, starts_at, utcnow_iso(), code_id))
    else:
        db.execute_write("UPDATE license_activation_codes SET is_enabled = ?, updated_at = ? WHERE id = ?",
                         (1 if enabled else 0, utcnow_iso(), code_id))


def set_organization(db: Database, code_id: str, organization_id: str) -> None:
    db.execute_write("UPDATE license_activation_codes SET organization_id = ?, updated_at = ? WHERE id = ?",
                     (organization_id, utcnow_iso(), code_id))


def copy_assignments(db: Database, from_id: str, to_id: str, limit: int) -> int:
    """Carries the people on one license over to another (renewal), up to `limit` new seats. Returns how many."""
    if limit <= 0:
        return 0
    have = {a["user_id"] for a in list_assignments(db, to_id)}
    n = 0
    for a in list_assignments(db, from_id):
        if n >= limit:
            break
        if a["user_id"] in have:
            continue
        assign_user_to_code(db, to_id, a["user_id"])
        n += 1
    return n


def delete_activation_code(db: Database, code_id: str) -> None:
    db.execute_write("DELETE FROM license_activation_codes WHERE id = ?", (code_id,))


def count_assignments(db: Database, code_id: str) -> int:
    row = db.fetch_one("SELECT COUNT(*) AS n FROM license_code_assignments WHERE code_id = ?", (code_id,))
    return int(row["n"]) if row else 0


def list_assignments(db: Database, code_id: str) -> list[dict]:
    return db.fetch_all(
        """
        SELECT a.user_id, a.assigned_at, u.full_name, u.email
        FROM license_code_assignments a
        JOIN users u ON u.id = a.user_id
        WHERE a.code_id = ?
        ORDER BY a.assigned_at
        """,
        (code_id,),
    )


def get_assignment(db: Database, code_id: str, user_id: str) -> Optional[dict]:
    return db.fetch_one(
        "SELECT * FROM license_code_assignments WHERE code_id = ? AND user_id = ?", (code_id, user_id)
    )


def assign_user_to_code(db: Database, code_id: str, user_id: str) -> None:
    db.execute_write(
        "INSERT INTO license_code_assignments (id, code_id, user_id, assigned_at) VALUES (?, ?, ?, ?)",
        (new_uuid(), code_id, user_id, utcnow_iso()),
    )


def remove_user_from_code(db: Database, code_id: str, user_id: str) -> None:
    db.execute_write(
        "DELETE FROM license_code_assignments WHERE code_id = ? AND user_id = ?", (code_id, user_id)
    )


def org_has_active_license(db: Database, organization_id: Optional[str] = None) -> bool:
    """Is there an active license (switched on, started, not past its last day)? With an organization: that
    organization's (licenses not yet tied to an organization count for everyone). Without: any organization's.
    This gates the admin / superuser menus until a license is registered and running.

    Dates are ISO strings, so plain string comparison is correct on both engines."""
    today = date.today().isoformat()
    sql = f"SELECT 1 AS found FROM license_activation_codes c WHERE {ACTIVE}"
    params: list = [today, today]
    if organization_id:
        sql += " AND (c.organization_id = ? OR c.organization_id IS NULL)"
        params.append(organization_id)
    return db.fetch_one(sql + " LIMIT 1", tuple(params)) is not None


def user_has_seat(db: Database, user_id: str) -> bool:
    """Whether this user holds a seat on a license that is active right now: the login gate's source of truth
    (see auth_service._require_license_seat). A scheduled renewal gives no access until its start date, a license
    the superuser switched off gives none at all, and an expired one stops on its own the day after expires_at."""
    today = date.today().isoformat()
    row = db.fetch_one(
        f"""
        SELECT 1 AS found
        FROM license_code_assignments a
        JOIN license_activation_codes c ON c.id = a.code_id
        WHERE a.user_id = ? AND {ACTIVE}
        LIMIT 1
        """,
        (user_id, today, today),
    )
    return row is not None


# -------------------------------- Features ----------------------------------

def list_features(db: Database, plan_id: str) -> list[dict]:
    return db.fetch_all(
        "SELECT * FROM license_features WHERE plan_id = ? ORDER BY sort_order, created_at", (plan_id,)
    )


def get_feature(db: Database, feature_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM license_features WHERE id = ?", (feature_id,))


def create_feature(db: Database, *, plan_id: str, text: str, sort_order: int) -> dict:
    feature_id = new_uuid()
    db.execute_write(
        """
        INSERT INTO license_features (id, plan_id, text, sort_order, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (feature_id, plan_id, text, sort_order, utcnow_iso()),
    )
    return get_feature(db, feature_id)


def update_feature(db: Database, feature_id: str, fields: dict) -> Optional[dict]:
    if not fields:
        return get_feature(db, feature_id)
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    db.execute_write(f"UPDATE license_features SET {set_clause} WHERE id = ?", list(fields.values()) + [feature_id])
    return get_feature(db, feature_id)


def delete_feature(db: Database, feature_id: str) -> None:
    db.execute_write("DELETE FROM license_features WHERE id = ?", (feature_id,))

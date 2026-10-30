"""
Raw, parameterized SQL for the plan-based feature management system
(`app_features` + `app_feature_plan_assignments`) — see
app/models/feature.py's docstring for what these are and how they relate
to license_features / license_plans. Reads `license_plans` and
`license_activation_codes` too (for plan names/keys and for computing which
plan(s) are currently active), but never writes to them.
"""
from datetime import date
from typing import Optional

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database

# --------------------------------- Catalog -----------------------------------

def list_features(db: Database) -> list[dict]:
    return db.fetch_all("SELECT * FROM app_features ORDER BY name")


def get_feature(db: Database, feature_id: str) -> Optional[dict]:
    return db.fetch_one("SELECT * FROM app_features WHERE id = ?", (feature_id,))


def get_feature_by_key(db: Database, key: str) -> Optional[dict]:
    # Backtick-quoted for the same reason as license_plans.key — `key` is a
    # reserved word in MySQL, and backticks are accepted by SQLite too.
    return db.fetch_one("SELECT * FROM app_features WHERE `key` = ?", (key,))


def create_feature(db: Database, *, key: str, name: str, description: Optional[str]) -> dict:
    feature_id = new_uuid()
    now = utcnow_iso()
    db.execute_write(
        "INSERT INTO app_features (id, `key`, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (feature_id, key, name, description, now, now),
    )
    return get_feature(db, feature_id)


def update_feature(db: Database, feature_id: str, fields: dict) -> Optional[dict]:
    if not fields:
        return get_feature(db, feature_id)
    fields = {**fields, "updated_at": utcnow_iso()}
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    db.execute_write(f"UPDATE app_features SET {set_clause} WHERE id = ?", list(fields.values()) + [feature_id])
    return get_feature(db, feature_id)


def delete_feature(db: Database, feature_id: str) -> None:
    db.execute_write("DELETE FROM app_features WHERE id = ?", (feature_id,))


# ------------------------------- Plan assignments ----------------------------

def list_assignments_for_feature(db: Database, feature_id: str) -> list[dict]:
    return db.fetch_all(
        """
        SELECT a.*, p.`key` AS plan_key, p.name AS plan_name
        FROM app_feature_plan_assignments a
        JOIN license_plans p ON p.id = a.plan_id
        WHERE a.feature_id = ?
        ORDER BY p.sort_order
        """,
        (feature_id,),
    )


def get_assignment(db: Database, feature_id: str, plan_id: str) -> Optional[dict]:
    return db.fetch_one(
        "SELECT * FROM app_feature_plan_assignments WHERE feature_id = ? AND plan_id = ?",
        (feature_id, plan_id),
    )


def upsert_assignment(db: Database, *, feature_id: str, plan_id: str, enabled: bool, is_default: bool) -> dict:
    existing = get_assignment(db, feature_id, plan_id)
    now = utcnow_iso()
    if existing:
        db.execute_write(
            "UPDATE app_feature_plan_assignments SET enabled = ?, is_default = ?, updated_at = ? WHERE id = ?",
            (enabled, is_default, now, existing["id"]),
        )
        return get_assignment(db, feature_id, plan_id)
    assignment_id = new_uuid()
    db.execute_write(
        """
        INSERT INTO app_feature_plan_assignments (id, feature_id, plan_id, enabled, is_default, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (assignment_id, feature_id, plan_id, enabled, is_default, now, now),
    )
    return get_assignment(db, feature_id, plan_id)


def remove_assignment(db: Database, feature_id: str, plan_id: str) -> None:
    """Unassigns a feature from one plan — half of "move a feature from one
    plan to another" (remove here, upsert_assignment the destination plan).
    Removing a feature's only remaining assignment just leaves it
    catalogued but unused; the feature row itself isn't touched."""
    db.execute_write(
        "DELETE FROM app_feature_plan_assignments WHERE feature_id = ? AND plan_id = ?",
        (feature_id, plan_id),
    )


def list_enabled_feature_keys_for_plans(db: Database, plan_ids: list[str]) -> list[str]:
    if not plan_ids:
        return []
    placeholders = ", ".join(["?"] * len(plan_ids))
    rows = db.fetch_all(
        f"""
        SELECT DISTINCT f.`key` AS feature_key
        FROM app_feature_plan_assignments a
        JOIN app_features f ON f.id = a.feature_id
        WHERE a.plan_id IN ({placeholders}) AND a.enabled = 1 AND a.is_default = 1
        """,
        tuple(plan_ids),
    )
    return [r["feature_key"] for r in rows]


def list_active_plans(db: Database, org_ids: Optional[list[str]] = None) -> list[dict]:
    """Distinct plans currently backed by at least one non-expired
    activation code — what "the customer's purchased plan and activated
    license" resolves to for feature-gating purposes. Mirrors
    licensing_repo.org_has_active_license's expiry check but returns which
    plan(s), not just whether any exist. "Active" = switched on, started, not past its last day. With
    `org_ids`, only those organizations' licenses count (plus licenses not tied to an organization yet);
    without, every organization's."""
    today = date.today().isoformat()
    sql = """
        SELECT DISTINCT p.id AS plan_id, p.`key` AS plan_key
        FROM license_activation_codes c
        JOIN license_plans p ON p.id = c.plan_id
        WHERE c.is_enabled = 1 AND (c.starts_at IS NULL OR c.starts_at <= ?) AND c.expires_at >= ?
        """
    params: list = [today, today]
    if org_ids:
        sql += " AND (c.organization_id IS NULL OR c.organization_id IN (" + ", ".join("?" for _ in org_ids) + "))"
        params += list(org_ids)
    return db.fetch_all(sql, tuple(params))


def list_plan_state(db: Database, plan_ids: list[str]) -> dict[str, bool]:
    """feature key -> is it on by the plan(s)? Only features assigned to at least one plan appear
    (a catalogued feature no plan mentions is unmanaged, so callers treat it as on).
    On = enabled AND default on at least one active plan; "optional" add-ons are off unless an
    organization override turns them on."""
    rows = db.fetch_all(
        """
        SELECT f.`key` AS feature_key, a.plan_id AS plan_id, a.enabled AS enabled, a.is_default AS is_default
        FROM app_feature_plan_assignments a JOIN app_features f ON f.id = a.feature_id
        """
    )
    out: dict[str, bool] = {}
    for r in rows:
        on = r["plan_id"] in plan_ids and bool(r["enabled"]) and bool(r["is_default"])
        out[r["feature_key"]] = out.get(r["feature_key"], False) or on
    return out


# ----------------------- Per-organization overrides ---------------------------

def list_overrides_for_org(db: Database, organization_id: str) -> dict[str, bool]:
    """feature key -> forced on/off for this organization."""
    rows = db.fetch_all(
        """
        SELECT f.`key` AS feature_key, o.enabled AS enabled
        FROM org_feature_overrides o JOIN app_features f ON f.id = o.feature_id
        WHERE o.organization_id = ?
        """,
        (organization_id,),
    )
    return {r["feature_key"]: bool(r["enabled"]) for r in rows}


def count_overrides_by_org(db: Database) -> dict[str, int]:
    rows = db.fetch_all("SELECT organization_id, COUNT(*) AS n FROM org_feature_overrides GROUP BY organization_id")
    return {r["organization_id"]: int(r["n"]) for r in rows}


def set_override(db: Database, *, organization_id: str, feature_id: str, enabled: bool) -> None:
    now = utcnow_iso()
    existing = db.fetch_one(
        "SELECT id FROM org_feature_overrides WHERE organization_id = ? AND feature_id = ?", (organization_id, feature_id)
    )
    if existing:
        db.execute_write("UPDATE org_feature_overrides SET enabled = ?, updated_at = ? WHERE id = ?", (enabled, now, existing["id"]))
    else:
        db.execute_write(
            "INSERT INTO org_feature_overrides (id, organization_id, feature_id, enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (new_uuid(), organization_id, feature_id, enabled, now, now),
        )


def clear_override(db: Database, *, organization_id: str, feature_id: str) -> None:
    db.execute_write(
        "DELETE FROM org_feature_overrides WHERE organization_id = ? AND feature_id = ?", (organization_id, feature_id)
    )


# --------------------- Which organization(s) a user belongs to ----------------

def project_orgs_for_user(db: Database, user_id: str) -> list[str]:
    """Organizations of the projects this user manages, else of the projects they are a member of / assigned to."""
    managed = db.fetch_all(
        "SELECT DISTINCT organization_id FROM projects WHERE manager_id = ? AND organization_id IS NOT NULL", (user_id,)
    )
    if managed:
        return sorted(r["organization_id"] for r in managed)
    worked = db.fetch_all(
        """
        SELECT DISTINCT p.organization_id AS organization_id
        FROM projects p
        WHERE p.organization_id IS NOT NULL AND (
            p.id IN (SELECT project_id FROM project_members WHERE user_id = ?)
            OR p.id IN (SELECT project_id FROM project_assignments WHERE user_id = ?))
        """,
        (user_id, user_id),
    )
    return sorted(r["organization_id"] for r in worked)


def list_organizations(db: Database) -> list[dict]:
    return db.fetch_all("SELECT id, name, is_active FROM organizations ORDER BY name")


def list_user_stubs(db: Database) -> list[dict]:
    return db.fetch_all("SELECT id, role, is_superuser, manager_id, organization_id FROM users")

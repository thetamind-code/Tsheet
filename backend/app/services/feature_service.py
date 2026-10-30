"""
Business logic for the plan-based feature management system — see
app/models/feature.py's docstring for the concepts (feature catalog vs.
per-plan assignment vs. the computed "effective" features for the org).
"""
from typing import Optional

from app.db.database import Database
from app.gateway.errors import ConflictError, NotFoundError
from app.models.feature import (
    EffectiveFeaturesOut,
    FeatureOut,
    FeaturePlanAssignmentOut,
    OrgFeatureOut,
    OrgFeatureSummaryOut,
)
from app.repositories import feature_repo, licensing_repo, user_repo


def _assemble(db: Database, feature: dict) -> FeatureOut:
    assignments = feature_repo.list_assignments_for_feature(db, feature["id"])
    return FeatureOut(
        id=feature["id"],
        key=feature["key"],
        name=feature["name"],
        description=feature.get("description"),
        created_at=str(feature["created_at"]),
        updated_at=str(feature["updated_at"]),
        assignments=[
            FeaturePlanAssignmentOut(
                plan_id=a["plan_id"],
                plan_key=a["plan_key"],
                plan_name=a["plan_name"],
                enabled=bool(a["enabled"]),
                is_default=bool(a["is_default"]),
            )
            for a in assignments
        ],
    )


def list_features(db: Database) -> list[FeatureOut]:
    return [_assemble(db, f) for f in feature_repo.list_features(db)]


def _require_feature(db: Database, feature_id: str) -> dict:
    feature = feature_repo.get_feature(db, feature_id)
    if not feature:
        raise NotFoundError("Feature not found.")
    return feature


def _require_plan(db: Database, plan_id: str) -> dict:
    plan = licensing_repo.get_plan(db, plan_id)
    if not plan:
        raise NotFoundError("License plan not found.")
    return plan


def create_feature(db: Database, *, key: str, name: str, description: Optional[str]) -> FeatureOut:
    if feature_repo.get_feature_by_key(db, key):
        raise ConflictError(f"A feature with key '{key}' already exists.")
    feature = feature_repo.create_feature(db, key=key, name=name, description=description)
    return _assemble(db, feature)


def update_feature(db: Database, feature_id: str, *, name: Optional[str], description: Optional[str]) -> FeatureOut:
    _require_feature(db, feature_id)
    fields = {}
    if name is not None:
        fields["name"] = name
    if description is not None:
        fields["description"] = description
    feature = feature_repo.update_feature(db, feature_id, fields)
    return _assemble(db, feature)


def delete_feature(db: Database, feature_id: str) -> None:
    _require_feature(db, feature_id)
    feature_repo.delete_feature(db, feature_id)


def set_feature_plan_assignment(
    db: Database, feature_id: str, *, plan_id: str, enabled: bool, is_default: bool
) -> FeatureOut:
    """Assigns (or re-configures) this feature on one plan. Calling this for
    a plan the feature isn't yet assigned to adds the assignment; calling
    it again just updates enabled/is_default in place. To move a feature
    from one plan to the other, the frontend calls this for the
    destination plan and remove_feature_plan_assignment for the source."""
    _require_feature(db, feature_id)
    _require_plan(db, plan_id)
    feature_repo.upsert_assignment(db, feature_id=feature_id, plan_id=plan_id, enabled=enabled, is_default=is_default)
    return _assemble(db, feature_repo.get_feature(db, feature_id))


def remove_feature_plan_assignment(db: Database, feature_id: str, plan_id: str) -> FeatureOut:
    _require_feature(db, feature_id)
    feature_repo.remove_assignment(db, feature_id, plan_id)
    return _assemble(db, feature_repo.get_feature(db, feature_id))


def get_effective_features(db: Database) -> EffectiveFeaturesOut:
    """What's actually turned on for the org right now: the union of every
    enabled feature across whichever plan(s) have a non-expired activation
    code registered. Empty until a code is registered — same "not licensed
    yet" default as everything else this module gates."""
    active_plans = feature_repo.list_active_plans(db)
    plan_ids = [p["plan_id"] for p in active_plans]
    plan_keys = [p["plan_key"] for p in active_plans]
    enabled_keys = feature_repo.list_enabled_feature_keys_for_plans(db, plan_ids)
    return EffectiveFeaturesOut(plan_ids=plan_ids, plan_keys=plan_keys, enabled_feature_keys=sorted(enabled_keys))


# --------------------------------------------------------------------------
# Effective features per customer (organization)
#
#   effective(feature, organization) =
#       the organization's override, if one exists
#       otherwise what the active plan says (on = enabled AND default)
#       a feature no plan mentions, or no registered license yet => ON
#           (so nothing disappears until the superuser switches it off)
#   A user in several organizations gets a feature if ANY of them has it on; a user in
#   none (e.g. an unassigned admin) gets the plan setting. The superuser always has everything.
# --------------------------------------------------------------------------

MAX_CHAIN = 12  # reports-to hops followed when looking for a user's organization


def orgs_of_user(db: Database, user: dict) -> list[str]:
    """The organization(s) a user belongs to: their own (an Admin is tied to one), else the
    projects they manage, else the projects they work on, else whatever their manager has."""
    seen: set[str] = set()
    current: Optional[dict] = user
    for _ in range(MAX_CHAIN):
        if not current or current["id"] in seen:
            break
        seen.add(current["id"])
        if current.get("organization_id"):
            return [current["organization_id"]]
        found = feature_repo.project_orgs_for_user(db, current["id"])
        if found:
            return found
        boss = current.get("manager_id")
        current = user_repo.get_by_id(db, boss) if boss else None
    return []


def _plan_view(db: Database, org_ids: Optional[list[str]] = None) -> tuple[bool, dict[str, bool]]:
    """Which plans are active: those licensed to these organizations (every organization's when none are given)."""
    plan_ids = [p["plan_id"] for p in feature_repo.list_active_plans(db, org_ids)]
    return bool(plan_ids), feature_repo.list_plan_state(db, plan_ids)


def _plan_on(has_plan: bool, state: dict[str, bool], key: str) -> bool:
    if not has_plan or key not in state:
        return True
    return state[key]


def effective_for_orgs(db: Database, org_ids: list[str]) -> dict[str, bool]:
    """feature key -> on/off for someone in these organizations (every catalogued feature is listed)."""
    has_plan, state = _plan_view(db, org_ids)
    overrides = [feature_repo.list_overrides_for_org(db, o) for o in org_ids]
    out: dict[str, bool] = {}
    for f in feature_repo.list_features(db):
        key = f["key"]
        base = _plan_on(has_plan, state, key)
        out[key] = any(o.get(key, base) for o in overrides) if overrides else base
    return out


def features_for_user(db: Database, user: dict) -> dict[str, bool]:
    if user.get("is_superuser"):
        return {f["key"]: True for f in feature_repo.list_features(db)}
    return effective_for_orgs(db, orgs_of_user(db, user))


def is_feature_enabled(db: Database, feature_key: str, user: Optional[dict] = None) -> bool:
    """True when `feature_key` is available. With a user, their organization's override is honoured;
    without one, only the plan counts. A key that isn't in the catalog is always on."""
    flags = features_for_user(db, user) if user is not None else effective_for_orgs(db, [])
    return flags.get(feature_key, True)


# ------------------------------ Per-customer screen -----------------------------

SHARED_MAX_USERS = 25  # up to this many users: share an installation; above it: a dedicated deployment


def list_org_summaries(db: Database) -> list[OrgFeatureSummaryOut]:
    members: dict[str, int] = {}
    for u in feature_repo.list_user_stubs(db):
        if u.get("is_superuser"):
            continue
        for oid in orgs_of_user(db, u):
            members[oid] = members.get(oid, 0) + 1
    overrides = feature_repo.count_overrides_by_org(db)
    return [
        OrgFeatureSummaryOut(
            id=o["id"], name=o["name"], user_count=members.get(o["id"], 0), override_count=overrides.get(o["id"], 0),
            suggested_deployment="shared" if members.get(o["id"], 0) <= SHARED_MAX_USERS else "dedicated",
        )
        for o in feature_repo.list_organizations(db)
    ]


def org_features(db: Database, organization_id: str) -> list[OrgFeatureOut]:
    if not any(o["id"] == organization_id for o in feature_repo.list_organizations(db)):
        raise NotFoundError("Organization not found.")
    has_plan, state = _plan_view(db, [organization_id])
    overrides = feature_repo.list_overrides_for_org(db, organization_id)
    out = []
    for f in feature_repo.list_features(db):
        plan_on = _plan_on(has_plan, state, f["key"])
        override = overrides.get(f["key"])
        out.append(
            OrgFeatureOut(
                feature_id=f["id"], key=f["key"], name=f["name"], description=f.get("description"),
                plan_enabled=plan_on, override=override, effective=plan_on if override is None else override,
            )
        )
    return out


def set_org_override(db: Database, organization_id: str, feature_id: str, enabled: Optional[bool]) -> list[OrgFeatureOut]:
    """enabled True/False forces the feature on/off for this organization; None clears the override (back to the plan)."""
    _require_feature(db, feature_id)
    if not any(o["id"] == organization_id for o in feature_repo.list_organizations(db)):
        raise NotFoundError("Organization not found.")
    if enabled is None:
        feature_repo.clear_override(db, organization_id=organization_id, feature_id=feature_id)
    else:
        feature_repo.set_override(db, organization_id=organization_id, feature_id=feature_id, enabled=enabled)
    return org_features(db, organization_id)

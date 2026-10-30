"""
Pydantic models for the plan-based feature management system.

A "feature" here is a single, stable, code-facing catalog entry (its
`key`) — distinct from `license_features` (app/models/licensing.py), which
is just the plain marketing bullet list a plan's Pricing card shows. A
feature in this module can be independently assigned to the Standard
and/or Premium plan, toggled on/off per plan without losing that
assignment, and marked default-vs-optional there. Nothing elsewhere in the
app currently reads a feature's `key` to gate behavior — this module only
builds the catalog, the per-plan assignments, and the "what's actually
turned on for the org right now" computation (see EffectiveFeaturesOut and
feature_service.get_effective_features). Wiring a real page or action
behind one of these keys later is a one-line
`feature_service.is_feature_enabled(db, "...")` check, not a new subsystem.
"""
from typing import Optional

from pydantic import BaseModel, Field


class FeaturePlanAssignmentOut(BaseModel):
    plan_id: str
    plan_key: str
    plan_name: str
    enabled: bool
    is_default: bool


class FeatureOut(BaseModel):
    id: str
    key: str
    name: str
    description: Optional[str] = None
    created_at: str
    updated_at: str
    # Only plans this feature is actually assigned to — a plan it has
    # never been assigned to simply doesn't appear here (see
    # feature_service for how the frontend treats "missing" vs "disabled").
    assignments: list[FeaturePlanAssignmentOut] = []


class FeatureCreateIn(BaseModel):
    key: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=1000)


class FeatureUpdateIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=1000)


class FeatureAssignmentIn(BaseModel):
    """Upserts this feature's assignment to one plan — posting the same
    plan_id again just updates enabled/is_default on the existing row.
    There's deliberately no separate PATCH for that, and no bulk "assign to
    both plans" call: the admin panel calls this once per plan."""

    plan_id: str
    enabled: bool = True
    is_default: bool = True


class EffectiveFeaturesOut(BaseModel):
    """What's actually turned on for the org right now, computed from
    whichever plan(s) have at least one non-expired activation code
    registered — see feature_service.get_effective_features. Empty until a
    code is registered, same "not licensed yet" default as every other
    licensing-gated capability in this app."""

    plan_ids: list[str]
    plan_keys: list[str]
    enabled_feature_keys: list[str]


class OrgFeatureSummaryOut(BaseModel):
    """One organization on the per-customer screen."""

    id: str
    name: str
    user_count: int
    override_count: int
    # Up to 25 users -> share an installation; above -> a dedicated deployment (a hint only).
    suggested_deployment: str


class OrgFeatureOut(BaseModel):
    """One feature as one organization sees it: what the plan says, any override, and the result."""

    feature_id: str
    key: str
    name: str
    description: Optional[str] = None
    plan_enabled: bool
    override: Optional[bool] = None  # None = no override, follow the plan
    effective: bool


class OrgFeatureSetIn(BaseModel):
    """True/False forces the feature on/off for the organization; null removes the override."""

    enabled: Optional[bool] = None


class MyFeaturesOut(BaseModel):
    """What the signed-in user's organization has on, for the menus and buttons (feature key -> on/off)."""

    features: dict[str, bool]

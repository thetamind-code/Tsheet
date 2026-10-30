"""
Admin endpoints for the plan-based feature management system — superuser
only, same gate as the rest of the licensing module (see
app/models/feature.py's docstring for the concepts).

Mounted at /licensing/features (a sibling of /licensing/plans etc. in
routers/licensing.py) rather than folded into that file, just to keep each
file a manageable size as the licensing module has grown. It shares the
same superuser gate and database dependency as routers/licensing.py.
"""
from fastapi import APIRouter, Depends

from app.db.database import Database, get_db
from app.dependencies import get_current_user, require_admin, require_superuser
from app.models.feature import (
    EffectiveFeaturesOut,
    FeatureAssignmentIn,
    FeatureCreateIn,
    FeatureOut,
    FeatureUpdateIn,
    MyFeaturesOut,
    OrgFeatureOut,
    OrgFeatureSetIn,
    OrgFeatureSummaryOut,
)
from app.services import feature_service

router = APIRouter(prefix="/licensing/features", tags=["feature-management"])


@router.get("", response_model=list[FeatureOut])
def list_features(current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return feature_service.list_features(db)


@router.get("/organizations", response_model=list[OrgFeatureSummaryOut])
def list_organizations(current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    """Organizations with their user counts and how many features are overridden for each."""
    return feature_service.list_org_summaries(db)


@router.get("/organizations/{organization_id}", response_model=list[OrgFeatureOut])
def get_organization_features(
    organization_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)
):
    """Every feature as this organization sees it: the plan's setting, any override, the effective result."""
    return feature_service.org_features(db, organization_id)


@router.put("/organizations/{organization_id}/{feature_id}", response_model=list[OrgFeatureOut])
def set_organization_feature(
    organization_id: str,
    feature_id: str,
    payload: OrgFeatureSetIn,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    """Force a feature on or off for one organization (enabled true/false), or clear the override (enabled null)."""
    return feature_service.set_org_override(db, organization_id, feature_id, payload.enabled)


@router.get("/effective", response_model=EffectiveFeaturesOut)
def get_effective_features(current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    """What's actually enabled for the org right now, computed from the
    active plan(s) behind a registered activation code. See
    feature_service.get_effective_features."""
    return feature_service.get_effective_features(db)


@router.post("", response_model=FeatureOut, status_code=201)
def create_feature(
    payload: FeatureCreateIn, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)
):
    return feature_service.create_feature(db, key=payload.key, name=payload.name, description=payload.description)


@router.patch("/{feature_id}", response_model=FeatureOut)
def update_feature(
    feature_id: str,
    payload: FeatureUpdateIn,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    return feature_service.update_feature(db, feature_id, name=payload.name, description=payload.description)


@router.delete("/{feature_id}", status_code=204)
def delete_feature(feature_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    feature_service.delete_feature(db, feature_id)


@router.put("/{feature_id}/assignments", response_model=FeatureOut)
def set_assignment(
    feature_id: str,
    payload: FeatureAssignmentIn,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    """Assigns this feature to one plan (or updates enabled/is_default if
    it's already assigned there). Call once per plan to assign to both
    Standard and Premium."""
    return feature_service.set_feature_plan_assignment(
        db, feature_id, plan_id=payload.plan_id, enabled=payload.enabled, is_default=payload.is_default
    )


@router.delete("/{feature_id}/assignments/{plan_id}", response_model=FeatureOut)
def remove_assignment(
    feature_id: str, plan_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)
):
    """Unassigns this feature from one plan — the other half of "move a
    feature from one plan to another" (assign the destination plan via
    PUT, then remove the source plan here)."""
    return feature_service.remove_feature_plan_assignment(db, feature_id, plan_id)


# Any signed-in user: what their organization has switched on (the app uses this to hide menus and buttons).
access_router = APIRouter(prefix="/features", tags=["feature-access"])


@access_router.get("/mine", response_model=MyFeaturesOut)
def my_features(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)):
    return MyFeaturesOut(features=feature_service.features_for_user(db, current_user))

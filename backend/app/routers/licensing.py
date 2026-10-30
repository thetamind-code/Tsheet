"""
Licensing / pricing endpoints.

Every route — reads included — requires the Superuser gate
(`require_superuser`): the pricing page is superuser-only, not just
admin-only (see app/dependencies.py for exactly what that checks).

Reuse note: to drop this module into another app, copy this file plus
models/licensing.py, repositories/licensing_repo.py, services/
licensing_service.py, and the three `license_*` tables (see the schema
files' comments) — then update the dependency import below to that app's
own superuser (or admin) gate.
"""
from typing import Optional

from fastapi import APIRouter, Depends

from app.db.database import Database, get_db
from app.dependencies import require_admin, require_superuser
from app.models.licensing import (
    ActivationCodeCreate,
    ActivationCodeOrg,
    ActivationCodeOut,
    AssignCodeUser,
    CheckoutOrderOut,
    CheckoutRequest,
    CheckoutVerifyRequest,
    FeatureCreate,
    FeatureUpdate,
    LicenseStatusOut,
    PaymentRecordOut,
    PaymentVerifiedOut,
    PlanCreate,
    PlanOut,
    PlanUpdate,
    PriceUpdate,
)
from app.gateway.errors import ForbiddenError
from app.services import licensing_service, org_scope

router = APIRouter(prefix="/licensing", tags=["licensing"])


# ---------------------------------- Reads -----------------------------------

@router.get("/status", response_model=LicenseStatusOut)
def get_status(current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """Org-level license status — whether at least one non-expired
    activation code has been registered. Drives the Superuser's nav: until
    this is true, AppShell.tsx limits them to just Admin Console and
    Activation Codes (see App.tsx, which fetches this once per superuser
    session)."""
    return licensing_service.get_status(db, current_user)


@router.get("/orders", response_model=list[PaymentRecordOut])
def list_payments(organization_id: Optional[str] = None, current_user: dict = Depends(require_admin),
                  db: Database = Depends(get_db)):
    """Purchase history: every organization's for the superuser, the admin's own organization's for an admin."""
    return licensing_service.list_payments(db, current_user, organization_id)


@router.get("/orders/latest-paid", response_model=Optional[PaymentVerifiedOut])
def get_latest_paid_payment(current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    """The most recent successfully-paid order, org-wide — backs the
    Pricing page's success banner so it's a persisted record a superuser
    always sees there, not just something that flashes up right after
    paying and is gone on the next refresh. `null` when nothing's been
    paid for yet."""
    return licensing_service.get_latest_paid_payment(db, current_user)


@router.get("/plans", response_model=list[PlanOut])
def list_plans(current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return licensing_service.list_plans(db)


@router.get("/plans/{plan_id}", response_model=PlanOut)
def get_plan(plan_id: str, current_user: dict = Depends(require_admin), db: Database = Depends(get_db)):
    return licensing_service.get_plan(db, plan_id)


# ---------------------------- Superuser: plans -------------------------------

@router.post("/plans", response_model=PlanOut, status_code=201)
def create_plan(
    payload: PlanCreate,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    return licensing_service.create_plan(db, key=payload.key, name=payload.name, sort_order=payload.sort_order)


@router.patch("/plans/{plan_id}", response_model=PlanOut)
def update_plan(
    plan_id: str,
    payload: PlanUpdate,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    return licensing_service.update_plan(db, plan_id, name=payload.name, sort_order=payload.sort_order)


@router.delete("/plans/{plan_id}", status_code=204)
def delete_plan(
    plan_id: str,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    licensing_service.delete_plan(db, plan_id)


# ---------------------------- Superuser: prices ------------------------------

@router.put("/plans/{plan_id}/prices/{billing_type}", response_model=PlanOut)
def update_price_meta(
    plan_id: str,
    billing_type: str,
    payload: PriceUpdate,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    """Note: this can no longer change the amount — see PriceUpdate's
    docstring. Only min_users and the optional fallback link."""
    return licensing_service.update_price_meta(
        db,
        plan_id,
        billing_type,
        min_users=payload.min_users,
        payment_url=payload.payment_url,
    )


# ---------------------------- Superuser: checkout -----------------------------

@router.post("/checkout", response_model=CheckoutOrderOut)
async def create_checkout(
    payload: CheckoutRequest,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Creates a Razorpay Order for the selected plan/billing type, priced
    from the database (never from the request) — see
    licensing_service.create_checkout_order."""
    return await licensing_service.create_checkout_order(
        db, current_user, plan_id=payload.plan_id, billing_type=payload.billing_type, seats=payload.seats,
        organization_id=payload.organization_id,
    )


@router.post("/checkout/verify", response_model=PaymentVerifiedOut)
def verify_checkout(
    payload: CheckoutVerifyRequest,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Confirms a payment Razorpay's Checkout widget reported client-side
    by re-deriving its signature server-side — see
    razorpay_client.verify_payment_signature for why this step can't be
    skipped. Returns the reference IDs + purchase details the Pricing page
    shows on success (see PaymentVerifiedOut)."""
    return licensing_service.verify_checkout_payment(
        db,
        razorpay_order_id=payload.razorpay_order_id,
        razorpay_payment_id=payload.razorpay_payment_id,
        razorpay_signature=payload.razorpay_signature,
        actor=current_user,
    )


# ---------------------------- Superuser: features -----------------------------

@router.post("/plans/{plan_id}/features", response_model=PlanOut, status_code=201)
def add_feature(
    plan_id: str,
    payload: FeatureCreate,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    return licensing_service.add_feature(db, plan_id, text=payload.text, sort_order=payload.sort_order)


@router.patch("/plans/{plan_id}/features/{feature_id}", response_model=PlanOut)
def update_feature(
    plan_id: str,
    feature_id: str,
    payload: FeatureUpdate,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    return licensing_service.update_feature(db, plan_id, feature_id, text=payload.text, sort_order=payload.sort_order)


@router.delete("/plans/{plan_id}/features/{feature_id}", response_model=PlanOut)
def delete_feature(
    plan_id: str,
    feature_id: str,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    return licensing_service.delete_feature(db, plan_id, feature_id)


# -------------------------- Superuser: activation codes -----------------------
# Codes are generated by the separate codegen/ app — these routes verify a
# submitted code's signature, register it, and map users onto it. They
# never generate a code themselves.

@router.get("/activation-codes", response_model=list[ActivationCodeOut])
def list_activation_codes(organization_id: Optional[str] = None, current_user: dict = Depends(require_admin),
                          db: Database = Depends(get_db)):
    """The superuser sees every license. An organization's admin sees only their own organization's, read-only:
    the activation code string itself is never sent to them."""
    scope = org_scope.scope_of(current_user)
    if scope is None:
        return licensing_service.list_activation_codes(db, organization_id)
    if organization_id and organization_id != scope:
        raise ForbiddenError("You don't have permission to perform this action.")
    codes = licensing_service.list_activation_codes(db, scope)
    return [c.model_copy(update={"code": ""}) for c in codes]


@router.post("/activation-codes", response_model=ActivationCodeOut, status_code=201)
def create_activation_code(
    payload: ActivationCodeCreate,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    return licensing_service.create_activation_code(db, code=payload.code, organization_id=payload.organization_id)


@router.patch("/activation-codes/{code_id}", response_model=ActivationCodeOut)
def set_code_organization(
    code_id: str,
    payload: ActivationCodeOrg,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    """Gives a license registered before licenses were per organization its organization (once)."""
    return licensing_service.set_code_organization(db, code_id, payload.organization_id)


@router.post("/activation-codes/{code_id}/expire", response_model=ActivationCodeOut)
def expire_license(code_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    """Ends the license now. A renewal waiting for this organization starts today."""
    return licensing_service.expire_license(db, code_id)


@router.post("/activation-codes/{code_id}/activate", response_model=ActivationCodeOut)
def activate_license(code_id: str, current_user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    """Starts a scheduled renewal now, or switches back on a license that was expired by hand. Refused while the
    organization has another active license."""
    return licensing_service.activate_license(db, code_id)


@router.delete("/activation-codes/{code_id}", status_code=204)
def delete_activation_code(
    code_id: str,
    current_user: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    licensing_service.delete_activation_code(db, code_id)


@router.post("/activation-codes/{code_id}/assignments", response_model=ActivationCodeOut, status_code=201)
def assign_user_to_code(
    code_id: str,
    payload: AssignCodeUser,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    """Superuser: any license. An organization's admin: only their own organization's licenses."""
    out = licensing_service.assign_user_to_code(db, code_id, payload.user_id, actor=current_user)
    return out if org_scope.scope_of(current_user) is None else out.model_copy(update={"code": ""})


@router.delete("/activation-codes/{code_id}/assignments/{user_id}", response_model=ActivationCodeOut)
def remove_user_from_code(
    code_id: str,
    user_id: str,
    current_user: dict = Depends(require_admin),
    db: Database = Depends(get_db),
):
    out = licensing_service.remove_user_from_code(db, code_id, user_id, actor=current_user)
    return out if org_scope.scope_of(current_user) is None else out.model_copy(update={"code": ""})

"""Business logic for the licensing module — assembling plans for display,
and validating admin writes. See licensing_repo.py's docstring for the
copy-paste-reusability intent."""
from datetime import date, timedelta
from typing import Optional

from app.core.config import settings
from app.db.database import Database
from app.gateway.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.models.licensing import (
    ALL_BILLING_TYPES,
    ActivationCodeOut,
    AssignedUserOut,
    CheckoutOrderOut,
    FeatureOut,
    PaymentRecordOut,
    PaymentVerifiedOut,
    PlanOut,
    PriceOut,
)
from app.repositories import licensing_repo
from app.services import activation_code, org_scope, razorpay_client


def _assemble(db: Database, plan: dict) -> PlanOut:
    prices = licensing_repo.list_prices(db, plan["id"])
    features = licensing_repo.list_features(db, plan["id"])
    return PlanOut(
        id=plan["id"],
        key=plan["key"],
        name=plan["name"],
        sort_order=plan["sort_order"],
        prices=[PriceOut(**p) for p in prices],
        features=[FeatureOut(**f) for f in features],
    )


def list_plans(db: Database) -> list[PlanOut]:
    return [_assemble(db, p) for p in licensing_repo.list_plans(db)]


def get_status(db: Database, user: Optional[dict] = None) -> dict:
    """License status the admin / superuser menus are gated on. The superuser: is any organization licensed.
    An admin: is *their* organization licensed (an admin not tied to one follows the superuser's view)."""
    org_id = None
    if user and not user.get("is_superuser") and user.get("organization_id"):
        org_id = user["organization_id"]
    return {"active": licensing_repo.org_has_active_license(db, org_id)}


def get_plan(db: Database, plan_id: str) -> PlanOut:
    plan = licensing_repo.get_plan(db, plan_id)
    if not plan:
        raise NotFoundError("License plan not found.")
    return _assemble(db, plan)


def _require_plan(db: Database, plan_id: str) -> dict:
    plan = licensing_repo.get_plan(db, plan_id)
    if not plan:
        raise NotFoundError("License plan not found.")
    return plan


def create_plan(db: Database, *, key: str, name: str, sort_order: int) -> PlanOut:
    if licensing_repo.get_plan_by_key(db, key):
        raise ConflictError(f"A plan with key '{key}' already exists.")
    plan = licensing_repo.create_plan(db, key=key, name=name, sort_order=sort_order)
    return _assemble(db, plan)


def update_plan(db: Database, plan_id: str, *, name: Optional[str], sort_order: Optional[int]) -> PlanOut:
    _require_plan(db, plan_id)
    fields = {}
    if name is not None:
        fields["name"] = name
    if sort_order is not None:
        fields["sort_order"] = sort_order
    plan = licensing_repo.update_plan(db, plan_id, fields)
    return _assemble(db, plan)


def delete_plan(db: Database, plan_id: str) -> None:
    _require_plan(db, plan_id)
    licensing_repo.delete_plan(db, plan_id)


def update_price_meta(
    db: Database,
    plan_id: str,
    billing_type: str,
    *,
    min_users: Optional[int],
    payment_url: Optional[str],
) -> PlanOut:
    """The amount itself isn't a parameter here on purpose — see
    PriceUpdate's docstring. This can only edit a price row that
    scripts/set_pricing.py already created."""
    _require_plan(db, plan_id)
    if billing_type not in ALL_BILLING_TYPES:
        raise NotFoundError(f"Unknown billing type '{billing_type}'.")
    updated = licensing_repo.update_price_meta(
        db, plan_id=plan_id, billing_type=billing_type, min_users=min_users, payment_url=payment_url
    )
    if not updated:
        raise NotFoundError(
            f"No price set for '{billing_type}' on this plan yet — run scripts/set_pricing.py to set an amount first."
        )
    return get_plan(db, plan_id)


def _purchase_org(db: Database, user: dict, requested: Optional[str]) -> str:
    """The organization a purchase is for. An organization's admin buys for their own; the superuser names one."""
    scope = org_scope.scope_of(user)
    if scope is None:
        if not requested:
            raise AppError("Choose the organization this license is for.", code="ORGANIZATION_REQUIRED", status_code=400)
        return _require_org(db, requested)["id"]
    if scope == org_scope.NO_ORG:
        raise AppError("Your account isn't tied to an organization yet.", code="ORGANIZATION_REQUIRED", status_code=400)
    if requested and requested != scope:
        raise ForbiddenError("You can only buy a license for your own organization.")
    return scope


async def create_checkout_order(
    db: Database, user: dict, *, plan_id: str, billing_type: str, seats: Optional[int] = None,
    organization_id: Optional[str] = None,
) -> CheckoutOrderOut:
    """Looks up the price server-side — never trusts a client-supplied
    amount — creates a Razorpay Order against it, and records the attempt
    in license_orders so /checkout/verify has something to check against.

    Enterprise billing types are priced per user: the final amount is
    price["price"] * seats, and seats must meet that price's min_users
    (the same floor the Pricing/Billing-Summary pages enforce client-side —
    this is the actual enforcement, since the client-side check is only a
    courtesy). Individual billing types are always exactly 1 seat
    regardless of what's sent, since they're a flat per-license amount."""
    plan = _require_plan(db, plan_id)
    org_id = _purchase_org(db, user, organization_id)
    price = licensing_repo.get_price(db, plan_id, billing_type)
    if not price:
        raise NotFoundError(f"No price set for '{billing_type}' on this plan yet.")

    is_enterprise = billing_type.startswith("enterprise")
    if is_enterprise:
        min_users = price["min_users"] or 1
        seats = seats or min_users
        if seats < min_users:
            raise AppError(
                f"This plan needs at least {min_users} users on an enterprise license.",
                code="SEATS_BELOW_MINIMUM",
                status_code=400,
            )
    else:
        seats = 1

    amount_paise = round(price["price"] * seats * 100)
    razorpay_order = await razorpay_client.create_order(
        amount_paise=amount_paise,
        currency=price["currency"],
        receipt=f"{plan['key']}:{billing_type}:{user['id']}"[:40],
    )
    licensing_repo.create_order(
        db,
        user_id=user["id"],
        plan_id=plan_id,
        billing_type=billing_type,
        amount=amount_paise / 100,
        currency=price["currency"],
        razorpay_order_id=razorpay_order["id"],
        seats=seats,
        organization_id=org_id,
    )
    return CheckoutOrderOut(
        order_id=razorpay_order["id"],
        amount=amount_paise,
        currency=price["currency"],
        key_id=settings.RAZORPAY_KEY_ID,
        plan_name=plan["name"],
        billing_type=billing_type,
        seats=seats,
    )


def _to_payment_verified_out(db: Database, order: dict, model=PaymentVerifiedOut, **extra) -> PaymentVerifiedOut:
    plan = licensing_repo.get_plan(db, order["plan_id"])
    org_name = order.get("organization_name")
    if org_name is None and order.get("organization_id"):
        org = db.fetch_one("SELECT name FROM organizations WHERE id = ?", (order["organization_id"],))
        org_name = org["name"] if org else None
    return model(
        status="paid",
        razorpay_order_id=order["razorpay_order_id"],
        razorpay_payment_id=order["razorpay_payment_id"],
        plan_id=order["plan_id"],
        plan_name=plan["name"] if plan else "Unknown plan",
        billing_type=order["billing_type"],
        seats=order["seats"],
        amount=order["amount"],
        currency=order["currency"],
        paid_at=order["updated_at"],
        organization_id=order.get("organization_id"),
        organization_name=org_name,
        **extra,
    )


def verify_checkout_payment(
    db: Database, *, razorpay_order_id: str, razorpay_payment_id: str, razorpay_signature: str,
    actor: Optional[dict] = None,
) -> PaymentVerifiedOut:
    """Confirms the payment server-side, marks the order 'paid', and hands
    back the reference IDs + purchase details the Pricing page shows on
    success — see PaymentVerifiedOut's docstring."""
    order = licensing_repo.get_order_by_razorpay_id(db, razorpay_order_id)
    if not order:
        raise NotFoundError("No matching checkout order found.")
    if actor is not None:
        org_scope.ensure_org(actor, order.get("organization_id"))

    valid = razorpay_client.verify_payment_signature(
        order_id=razorpay_order_id, payment_id=razorpay_payment_id, signature=razorpay_signature
    )
    if not valid:
        licensing_repo.mark_order_failed(db, order["id"])
        raise ForbiddenError("Payment signature verification failed.")

    paid = licensing_repo.mark_order_paid(db, order["id"], razorpay_payment_id=razorpay_payment_id)
    return _to_payment_verified_out(db, paid)


def get_latest_paid_payment(db: Database, user: Optional[dict] = None) -> Optional[PaymentVerifiedOut]:
    """Backs the Pricing page's success banner on every load (not just right after paying). The superuser sees
    the latest across organizations, an organization's admin the latest for their own."""
    scope = org_scope.scope_of(user) if user else None
    order = licensing_repo.get_latest_paid_order(db, scope)
    return _to_payment_verified_out(db, order) if order else None


def list_payments(db: Database, user: dict, organization_id: Optional[str] = None) -> list[PaymentRecordOut]:
    """Purchase history. The superuser: every organization's (optionally one); an admin: their own organization's."""
    scope = org_scope.scope_of(user)
    if scope is not None:
        if organization_id and organization_id != scope:
            raise ForbiddenError("You can only see your own organization's purchases.")
        organization_id = scope
    return [
        _to_payment_verified_out(db, o, model=PaymentRecordOut, buyer_name=o.get("buyer_name"))
        for o in licensing_repo.list_paid_orders(db, organization_id)
    ]


# ------------------------------ Activation codes -----------------------------

def license_status(code: dict, today: Optional[date] = None) -> str:
    """active | scheduled | expired | deactivated for a license row."""
    today = today or date.today()
    if activation_code.is_expired(code["expires_at"], as_of=today):
        return "expired"
    if not code.get("is_enabled", 1):
        return "deactivated"
    starts = code.get("starts_at")
    if starts and date.fromisoformat(activation_code.as_iso_date(starts)) > today:
        return "scheduled"
    return "active"


def _assemble_code(db: Database, code: dict, *, with_assignments: bool, note: Optional[str] = None) -> ActivationCodeOut:
    assigned = licensing_repo.list_assignments(db, code["id"]) if with_assignments else []
    # code["expires_at"] is a str on SQLite (TEXT column) but a
    # datetime.date on MySQL (DATE column) — normalize before handing it
    # to the Pydantic model (which declares expires_at: str) or is_expired.
    expires_at = activation_code.as_iso_date(code["expires_at"])
    return ActivationCodeOut(
        id=code["id"],
        code=code["code"],
        plan_id=code["plan_id"],
        plan_name=code["plan_name"],
        total_seats=code["total_seats"],
        expires_at=expires_at,
        is_expired=activation_code.is_expired(expires_at),
        organization_id=code.get("organization_id"),
        organization_name=code.get("organization_name"),
        starts_at=activation_code.as_iso_date(code["starts_at"]) if code.get("starts_at") else None,
        is_enabled=bool(code.get("is_enabled", 1)),
        status=license_status(code),
        note=note,
        assigned_count=len(assigned) if with_assignments else licensing_repo.count_assignments(db, code["id"]),
        created_at=code["created_at"],
        assigned_users=[
            AssignedUserOut(user_id=a["user_id"], full_name=a["full_name"], email=a["email"], assigned_at=a["assigned_at"])
            for a in assigned
        ],
    )


def list_activation_codes(db: Database, organization_id: Optional[str] = None) -> list[ActivationCodeOut]:
    return [_assemble_code(db, c, with_assignments=True) for c in licensing_repo.list_activation_codes(db, organization_id)]


def _require_org(db: Database, organization_id: str) -> dict:
    org = db.fetch_one("SELECT id, name FROM organizations WHERE id = ?", (organization_id,))
    if not org:
        raise NotFoundError("Organization not found.")
    return org


def _carry_over(db: Database, target: dict, source: Optional[dict]) -> int:
    """A renewal keeps the people who held seats on the license it follows (up to its own seat count)."""
    if not source or source["id"] == target["id"]:
        return 0
    room = target["total_seats"] - licensing_repo.count_assignments(db, target["id"])
    return licensing_repo.copy_assignments(db, source["id"], target["id"], room)


def create_activation_code(db: Database, *, code: str, organization_id: str) -> ActivationCodeOut:
    """Decodes and verifies the code's signature — the plan, seat count,
    and expiry date are never taken from anything the client types, only
    from what the signature vouches for. See
    app/services/activation_code.py.

    The license is registered for one organization. If that organization already has a license that hasn't
    ended, this one is a renewal: it starts the day after the current (latest-ending) license's last day, so two
    licenses of one organization never overlap, and the people on the current license move across with it."""
    try:
        payload = activation_code.decode_and_verify(code, secret=settings.ACTIVATION_CODE_SECRET)
    except ValueError as exc:
        raise AppError(str(exc), code="INVALID_ACTIVATION_CODE", status_code=400) from exc

    org = _require_org(db, organization_id)
    plan = licensing_repo.get_plan_by_key(db, payload["plan"])
    if not plan:
        raise NotFoundError(f"This code is for an unknown plan ('{payload['plan']}').")
    if licensing_repo.get_activation_code_by_value(db, code):
        raise ConflictError("This activation code is already registered.")
    if activation_code.is_expired(payload["exp"]):
        raise AppError(
            f"This activation code already expired on {payload['exp']}.",
            code="ACTIVATION_CODE_EXPIRED",
            status_code=400,
        )

    follows = licensing_repo.latest_live_license(db, organization_id)
    starts = date.today()
    if follows:
        starts = max(starts, date.fromisoformat(activation_code.as_iso_date(follows["expires_at"])) + timedelta(days=1))
    if starts > date.fromisoformat(payload["exp"]):
        raise AppError(
            f"This code ends on {payload['exp']}, before {org['name']}'s current license does "
            f"({activation_code.as_iso_date(follows['expires_at'])}), so it could never start.",
            code="ACTIVATION_CODE_TOO_EARLY",
            status_code=400,
        )
    created = licensing_repo.create_activation_code(
        db, code=code, plan_id=plan["id"], total_seats=payload["seats"], expires_at=payload["exp"],
        organization_id=organization_id, starts_at=starts.isoformat(),
    )
    note = None
    if starts > date.today():
        moved = _carry_over(db, created, follows)
        note = (f"Registered as a renewal for {org['name']}: it starts on {starts.isoformat()}, the day after the current license ends."
                + (f" {moved} user{'s' if moved != 1 else ''} will carry over." if moved else ""))
    return _assemble_code(db, created, with_assignments=True, note=note)


def user_has_active_seat(db: Database, user_id: str) -> bool:
    """The login gate's source of truth — see auth_service._require_license_seat."""
    return licensing_repo.user_has_seat(db, user_id)


def _require_code(db: Database, code_id: str) -> dict:
    code = licensing_repo.get_activation_code(db, code_id)
    if not code:
        raise NotFoundError("Activation code not found.")
    return code


def delete_activation_code(db: Database, code_id: str) -> None:
    _require_code(db, code_id)
    licensing_repo.delete_activation_code(db, code_id)


def set_code_organization(db: Database, code_id: str, organization_id: str) -> ActivationCodeOut:
    code = _require_code(db, code_id)
    if code.get("organization_id"):
        raise ConflictError("This license already belongs to an organization.")
    _require_org(db, organization_id)
    licensing_repo.set_organization(db, code_id, organization_id)
    return _assemble_code(db, _require_code(db, code_id), with_assignments=True)


def expire_license(db: Database, code_id: str) -> ActivationCodeOut:
    """Ends a license now, by hand. Anyone whose only seat was on it can no longer sign in. If the organization has
    a renewal waiting, the renewal starts today (the rule is "a renewal runs once the current license has ended",
    and it just has)."""
    code = _require_code(db, code_id)
    status = license_status(code)
    if status == "expired":
        raise ConflictError(f"This license already ended on {activation_code.as_iso_date(code['expires_at'])}.")
    if status == "deactivated":
        raise ConflictError("This license is already expired.")
    licensing_repo.set_enabled(db, code_id, False)
    note = "License expired. People assigned only to it can no longer sign in."
    org_id = code.get("organization_id")
    if org_id and status == "active" and not licensing_repo.active_license(db, org_id):
        nxt = licensing_repo.earliest_scheduled(db, org_id, exclude_id=code_id)
        if nxt:
            licensing_repo.set_enabled(db, nxt["id"], True, starts_at=date.today().isoformat())
            moved = _carry_over(db, nxt, code)
            note = (f"License expired. The renewal ({nxt['plan_name']}, {nxt['total_seats']} seats) started today"
                    + (f" and {moved} user{'s' if moved != 1 else ''} moved across." if moved else "."))
    return _assemble_code(db, _require_code(db, code_id), with_assignments=True, note=note)


def activate_license(db: Database, code_id: str) -> ActivationCodeOut:
    """Starts a scheduled renewal early, or switches back on a license that was expired by hand. Refused while the
    organization has another active license: a renewal only takes over once the current one has ended (expire the
    current one first if it should end now)."""
    code = _require_code(db, code_id)
    status = license_status(code)
    if status == "expired":
        raise ConflictError(f"This license ended on {activation_code.as_iso_date(code['expires_at'])}. Register a new code to renew.")
    if status == "active":
        raise ConflictError("This license is already active.")
    org_id = code.get("organization_id")
    if org_id:
        current = licensing_repo.active_license(db, org_id, exclude_id=code_id)
        if current:
            raise ConflictError(
                f"{code.get('organization_name') or 'This organization'} already has an active license ({current['plan_name']}, "
                f"ends {activation_code.as_iso_date(current['expires_at'])}). A renewal starts after it ends. "
                f"To switch now, expire the current license first."
            )
    starts = code.get("starts_at")
    start_today = (not starts) or date.fromisoformat(activation_code.as_iso_date(starts)) > date.today()
    licensing_repo.set_enabled(db, code_id, True, starts_at=date.today().isoformat() if start_today else None)
    moved = 0
    if org_id:
        moved = _carry_over(db, _require_code(db, code_id), licensing_repo.previous_license(db, org_id, code_id))
    note = "License activated." + (f" {moved} user{'s' if moved != 1 else ''} moved across from the previous license." if moved else "")
    return _assemble_code(db, _require_code(db, code_id), with_assignments=True, note=note)


def _ensure_actor_org(actor: dict, code: dict) -> None:
    """An organization's admin may only touch their own organization's licenses (a legacy license with no
    organization belongs to nobody yet, so it is the superuser's alone)."""
    org_scope.ensure_org(actor, code.get("organization_id"))


def assign_user_to_code(db: Database, code_id: str, user_id: str, actor: Optional[dict] = None) -> ActivationCodeOut:
    code = _require_code(db, code_id)
    if actor is not None:
        _ensure_actor_org(actor, code)
    code_expires_at = activation_code.as_iso_date(code["expires_at"])
    if activation_code.is_expired(code_expires_at):
        raise ConflictError(f"This activation code expired on {code_expires_at} — it can't be assigned anymore.")
    if not code.get("is_enabled", 1):
        raise ConflictError("This license was expired by hand. Activate it before assigning people.")
    if code.get("organization_id") and user_id not in org_scope.org_user_ids(db, code["organization_id"]):
        org_label = code.get("organization_name") or "this license's organization"
        raise ConflictError(f"This user doesn't belong to {org_label}.")
    if licensing_repo.get_assignment(db, code_id, user_id):
        raise ConflictError("This user is already assigned to this code.")
    if licensing_repo.count_assignments(db, code_id) >= code["total_seats"]:
        raise ConflictError(f"All {code['total_seats']} seats on this code are already assigned.")
    licensing_repo.assign_user_to_code(db, code_id, user_id)
    return _assemble_code(db, code, with_assignments=True)


def assign_new_user_seat(db: Database, user_id: str, actor: Optional[dict]) -> tuple[bool, str]:
    """Give a just-created user a seat on a valid license of their organization. Never raises: when nothing
    valid is available the user simply stays without a seat (and the message says why)."""
    from app.repositories import user_repo
    user = user_repo.get_by_id(db, user_id)
    org_id = org_scope.home_org(db, user) if user else None
    if not org_id:
        return False, "No license assigned: this person isn't tied to an organization yet."
    codes = licensing_repo.list_activation_codes(db, org_id)
    if not codes:
        return False, "No license assigned: your organization has no license."
    valid = [c for c in codes if license_status(c) == "active"]
    if not valid:
        return False, "No license assigned: there is no active license (expired, switched off or not started yet)."
    free = [c for c in valid if licensing_repo.count_assignments(db, c["id"]) < c["total_seats"]]
    if not free:
        return False, "No license assigned: all seats on your active license are already in use."
    code = free[0]
    try:
        assign_user_to_code(db, code["id"], user_id, actor=actor)
    except AppError as e:
        return False, f"No license assigned: {e.message}"
    return True, f"License seat assigned ({code.get('plan_name') or 'license'}, expires {activation_code.as_iso_date(code['expires_at'])})."


def remove_user_from_code(db: Database, code_id: str, user_id: str, actor: Optional[dict] = None) -> ActivationCodeOut:
    code = _require_code(db, code_id)
    if actor is not None:
        _ensure_actor_org(actor, code)
    licensing_repo.remove_user_from_code(db, code_id, user_id)
    return _assemble_code(db, code, with_assignments=True)


def add_feature(db: Database, plan_id: str, *, text: str, sort_order: int) -> PlanOut:
    _require_plan(db, plan_id)
    licensing_repo.create_feature(db, plan_id=plan_id, text=text, sort_order=sort_order)
    return get_plan(db, plan_id)


def update_feature(
    db: Database, plan_id: str, feature_id: str, *, text: Optional[str], sort_order: Optional[int]
) -> PlanOut:
    _require_plan(db, plan_id)
    feature = licensing_repo.get_feature(db, feature_id)
    if not feature or feature["plan_id"] != plan_id:
        raise NotFoundError("Feature not found on this plan.")
    fields = {}
    if text is not None:
        fields["text"] = text
    if sort_order is not None:
        fields["sort_order"] = sort_order
    licensing_repo.update_feature(db, feature_id, fields)
    return get_plan(db, plan_id)


def delete_feature(db: Database, plan_id: str, feature_id: str) -> PlanOut:
    _require_plan(db, plan_id)
    feature = licensing_repo.get_feature(db, feature_id)
    if not feature or feature["plan_id"] != plan_id:
        raise NotFoundError("Feature not found on this plan.")
    licensing_repo.delete_feature(db, feature_id)
    return get_plan(db, plan_id)

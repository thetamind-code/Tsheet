"""Free trials: a prospect asks on the landing page, a superuser approves, and Tsheet sets everything up.

Approving a request, in one transaction:
  1. creates the prospect's organization,
  2. creates their Admin login (no usable password yet),
  3. issues a short-lived activation code with the same signed format the licence generator produces
     (app/services/activation_code.py) and registers it, and
  4. assigns the admin a seat on it,
then emails them a link to choose a password. Access ends by itself: the login gate already refuses anyone
whose code has expired (licensing_repo.user_has_seat), so there is no clean-up job.
"""
import logging
import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Optional
from urllib.parse import urlencode

from app.core.config import settings
from app.core.security import format_datetime, generate_password_reset_token, hash_opaque_token, hash_password
from app.db.database import Database
from app.gateway.errors import AppError, ConflictError, NotFoundError
from app.models.trial import (
    TrialApprovedOut,
    TrialConfigOut,
    TrialPlanOut,
    TrialPublicOut,
    TrialRequestCreate,
    TrialRequestOut,
    TrialSettings,
)
from app.repositories import auth_repo, licensing_repo, organization_repo, trial_repo, user_repo
from app.core.default_password import DEFAULT_USER_PASSWORD
from app.services import activation_code, mailer, trial_sample_data

logger = logging.getLogger(__name__)

SETUP_LINK_HOURS = 72
MAX_PENDING = 300  # stops a flood of junk requests from growing the table without limit
PUBLIC_REPLY = "Thanks! We've received your request and will email you once it has been reviewed."

# ------------------------------ Small helpers ------------------------------

_hits: dict[str, list[float]] = {}
_hits_lock = threading.Lock()


def too_many_from(ip: Optional[str], *, limit: int = 5, window: int = 3600) -> bool:
    """Per-address limit on the public form (in memory — one backend process; the gateway's own rate limit still applies)."""
    key = ip or "unknown"
    now = time.time()
    with _hits_lock:
        recent = [t for t in _hits.get(key, []) if now - t < window]
        if len(recent) >= limit:
            _hits[key] = recent
            return True
        recent.append(now)
        _hits[key] = recent
        if len(_hits) > 5000:  # keep the dict small
            for k in [k for k, v in _hits.items() if not v or now - v[-1] >= window]:
                _hits.pop(k, None)
    return False


def _app_url(db: Database) -> str:
    try:
        from app.services.app_link import get_app_url
        return get_app_url(db)
    except Exception:
        return (settings.FRONTEND_URL or "").rstrip("/")


def _fmt_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d %b %Y")
    except Exception:
        return iso


def _html(title: str, paragraphs: list[str], button: Optional[tuple[str, str]] = None) -> Optional[str]:
    try:
        from app.services import email_template
        body = "".join(
            f'<p style="margin:0 0 14px;font-size:14px;line-height:1.55;color:#16213A;">{escape(p)}</p>' for p in paragraphs
        )
        return email_template.wrap(title, body, button=button)
    except Exception:  # an email must never fail because of its styling
        return None


def _send(to: str, subject: str, paragraphs: list[str], button: Optional[tuple[str, str]] = None) -> bool:
    text = "\n\n".join(paragraphs) + (f"\n\n{button[0]}: {button[1]}" if button else "")
    if not settings.SMTP_HOST:
        # mailer.send_email only logs the message in this case and returns normally, so don't report it as sent.
        logger.warning("SMTP_HOST is not configured — the trial email to %s was not sent.", to)
        return False
    try:
        mailer.send_email(to_email=to, subject=subject, text_body=text, html_body=_html(subject, paragraphs, button))
        return True
    except Exception:
        logger.exception("Couldn't send a trial email.")
        return False


# -------------------------------- Settings --------------------------------

def get_settings(db: Database) -> TrialSettings:
    row = trial_repo.get_settings(db)
    if not row:
        return TrialSettings()
    try:
        days = [int(x) for x in str(row["allowed_days"]).split(",") if x.strip()]
        return TrialSettings(
            enabled=bool(row["enabled"]), allowed_days=days, default_days=row["default_days"],
            plan_key=row["plan_key"], default_seats=row["default_seats"], max_seats=row["max_seats"],
            sample_data=bool(row.get("sample_data", 1)),
        ).normalised()
    except Exception:
        logger.exception("Stored trial settings are invalid — using the defaults.")
        return TrialSettings()


def save_settings(db: Database, new: TrialSettings) -> TrialSettings:
    new = new.normalised()
    if new.plan_key and not licensing_repo.get_plan_by_key(db, new.plan_key):
        raise NotFoundError(f"There is no licence plan with the key '{new.plan_key}'.")
    trial_repo.save_settings(db, new.model_dump())
    return get_settings(db)


def get_config(db: Database) -> TrialConfigOut:
    return TrialConfigOut(enabled=get_settings(db).enabled)


def list_plans(db: Database) -> list[TrialPlanOut]:
    return [TrialPlanOut(key=p["key"], name=p["name"]) for p in licensing_repo.list_plans(db)]


# --------------------------- Public: ask for a trial ---------------------------

def submit_request(db: Database, payload: TrialRequestCreate, ip: Optional[str]) -> TrialPublicOut:
    """Tells the visitor plainly when the email already has an account or an open request."""
    if not get_settings(db).enabled:
        raise AppError("Free trials aren't open for new requests right now.", code="TRIALS_CLOSED", status_code=403)
    if (payload.website or "").strip():  # honeypot
        return TrialPublicOut(message=PUBLIC_REPLY)
    if user_repo.get_by_email_ci(db, payload.email):
        raise AppError(
            "This email already has a Tsheet account. Please sign in, or use \"Forgot password?\" on the sign-in page.",
            code="TRIAL_EMAIL_HAS_ACCOUNT", status_code=409)
    if trial_repo.find_open_for_email(db, payload.email):
        raise AppError(
            "We already have a trial request for this email. We'll email you once it has been reviewed.",
            code="TRIAL_REQUEST_EXISTS", status_code=409)
    if trial_repo.count_pending(db) >= MAX_PENDING:
        raise AppError("We're getting a lot of requests right now — please try again later.", code="TRIALS_BUSY", status_code=503)

    row = trial_repo.create_request(
        db, full_name=payload.full_name, email=payload.email, company=payload.company,
        phone=(payload.phone or "").strip() or None, team_size=payload.team_size,
        message=(payload.message or "").strip() or None, ip=ip,
    )
    _send(
        payload.email, "We've received your Tsheet trial request",
        [f"Hi {payload.full_name},",
         "Thanks for asking to try Tsheet. We review every request personally and will email you as soon as yours is approved.",
         "There's nothing else you need to do."],
    )
    _notify_superusers(db, row)
    return TrialPublicOut(message=PUBLIC_REPLY)


def _notify_superusers(db: Database, row: dict) -> None:
    try:
        admins = db.fetch_all("SELECT email, full_name FROM users WHERE is_superuser = 1 AND role = 'admin'")
    except Exception:
        return
    for a in admins:
        _send(
            a["email"], f"New Tsheet trial request from {row['company']}",
            [f"Hi {a['full_name']},",
             f"{row['full_name']} ({row['email']}) from {row['company']} asked for a free trial for about {row['team_size']} "
             f"{'person' if row['team_size'] == 1 else 'people'}."]
            + ([f"Their note: {row['message']}"] if row.get("message") else [])
            + ["Review it under Trial Requests in the Product Management menu."],
            button=("Open Tsheet", _app_url(db)),
        )


# ------------------------------ Superuser: review ------------------------------

def _out(row: dict) -> TrialRequestOut:
    expires = activation_code.as_iso_date(row["expires_on"]) if row.get("expires_on") else None
    state, days_left = row["status"], None
    if row["status"] == "approved" and expires:
        days_left = (date.fromisoformat(expires) - date.today()).days
        state = "expired" if days_left < 0 else "active"
        days_left = max(days_left + 1, 0)  # "ends today" still counts as the last day
    return TrialRequestOut(
        id=row["id"], full_name=row["full_name"], email=row["email"], company=row["company"], phone=row.get("phone"),
        team_size=row["team_size"], message=row.get("message"), status=row["status"], state=state,
        requested_at=row["requested_at"], decided_at=row.get("decided_at"), decided_by_name=row.get("decided_by_name"),
        reject_reason=row.get("reject_reason"), trial_days=row.get("trial_days"), seats=row.get("seats"),
        expires_on=expires, days_left=days_left, organization_id=row.get("organization_id"),
        organization_name=row.get("organization_name"),
    )


def list_requests(db: Database, status: Optional[str] = None) -> list[TrialRequestOut]:
    if status and status not in ("pending", "approved", "rejected"):
        raise AppError("Unknown status filter.", code="BAD_FILTER", status_code=400)
    return [_out(r) for r in trial_repo.list_requests(db, status)]


def _require_pending(db: Database, request_id: str) -> dict:
    row = trial_repo.get_request(db, request_id)
    if not row:
        raise NotFoundError("Trial request not found.")
    if row["status"] != "pending":
        raise ConflictError(f"This request was already {row['status']}.")
    return row


def _free_org_name(db: Database, company: str) -> str:
    for candidate in [company, f"{company} (Trial)"] + [f"{company} (Trial {n})" for n in range(2, 30)]:
        if not organization_repo.get_by_name_ci(db, candidate[:255]):
            return candidate[:255]
    return f"{company[:230]} ({secrets.token_hex(3)})"


def approve(db: Database, request_id: str, approver: dict, *, days: int, seats: int, plan_key: Optional[str]) -> TrialApprovedOut:
    row = _require_pending(db, request_id)
    cfg = get_settings(db)
    if days not in cfg.allowed_days:
        raise AppError(
            f"Choose one of the configured trial lengths: {', '.join(str(d) for d in cfg.allowed_days)} days.",
            code="BAD_TRIAL_DAYS", status_code=400,
        )
    if seats < 1 or seats > cfg.max_seats:
        raise AppError(f"Seats must be between 1 and {cfg.max_seats}.", code="BAD_TRIAL_SEATS", status_code=400)
    if cfg.sample_data and seats < trial_sample_data.SEATS_NEEDED:
        raise AppError(
            f"The sample data adds a manager and an employee, so the trial needs at least {trial_sample_data.SEATS_NEEDED} seats. "
            "Raise the seats, or turn off sample data in the trial settings.",
            code="BAD_TRIAL_SEATS", status_code=400,
        )
    secret = settings.ACTIVATION_CODE_SECRET
    if not secret or secret == "change-this-shared-activation-code-secret":
        raise AppError(
            "ACTIVATION_CODE_SECRET isn't configured on the server yet, so a trial code can't be issued.",
            code="SECRET_NOT_SET", status_code=500,
        )
    plan = (licensing_repo.get_plan_by_key(db, plan_key or cfg.plan_key) if (plan_key or cfg.plan_key)
            else (licensing_repo.list_plans(db) or [None])[0])
    if not plan:
        raise NotFoundError("There's no licence plan to put the trial on. Check the plan in the trial settings.")
    if user_repo.get_by_email_ci(db, row["email"]):
        raise ConflictError(f"{row['email']} already has a Tsheet account, so a new trial login can't be created for it.")

    # 1) organization  2) admin login
    org = organization_repo.create_organization(
        db, name=_free_org_name(db, row["company"]), description=f"Free trial — {days} days", is_active=True,
    )
    user = user_repo.create_user(
        db, email=row["email"], full_name=row["full_name"], role="admin",
        hashed_password=hash_password(secrets.token_urlsafe(24)), auth_provider="local",
    )
    user_repo.update_user(db, user["id"], {"organization_id": org["id"]})

    # 3) signed trial code (the trial counts today as day 1)  4) seat for the admin
    expires_on = (date.today() + timedelta(days=days - 1)).isoformat()
    code = activation_code.generate_code(plan_key=plan["key"], seats=seats, expires_at=expires_on, secret=secret)
    code_id = trial_repo.create_trial_license(
        db, code=code, plan_id=plan["id"], seats=seats, starts_on=date.today().isoformat(), expires_on=expires_on,
        organization_id=org["id"], user_id=user["id"],
    )

    trial_repo.mark_approved(
        db, request_id, decided_by=approver["id"], trial_days=days, seats=seats, expires_on=expires_on,
        organization_id=org["id"], user_id=user["id"], code_id=code_id,
    )

    # 5) sample project, positions, bill codes, a manager, an employee and two tasks (never blocks the approval)
    sample, sample_ok = None, None
    if cfg.sample_data:
        try:
            info = trial_sample_data.seed(db, org=organization_repo.get_organization(db, org["id"]) or org, admin=user, code_id=code_id)
            sample_ok = True
            sample = (f"Sample data added: project \"{info['project_name']}\", a manager ({info['manager_email']}) and an "
                      f"employee ({info['employee_email']}) who reports to them.")
        except trial_sample_data.SampleDataError as e:
            sample_ok = False
            sample = f"The trial was approved, but the sample data couldn't be added ({e}). Details are in the server log."
    else:
        info = None

    # Password link, valid longer than a normal reset link because this is a welcome email.
    token = generate_password_reset_token()
    auth_repo.store_password_reset_token(
        db, user_id=user["id"], token_hash=hash_opaque_token(token),
        expires_at=format_datetime(datetime.now(timezone.utc) + timedelta(hours=SETUP_LINK_HOURS)),
    )
    link = f"{_app_url(db)}/#{urlencode({'reset_token': token})}"
    sent = _send(
        row["email"], "Your Tsheet free trial is ready",
        [f"Hi {row['full_name']},",
         f"Good news — your {days}-day Tsheet trial for {org['name']} has been approved. It runs through {_fmt_date(expires_on)}.",
         f"Use the link below to choose your password and sign in. It works for {SETUP_LINK_HOURS} hours and can be used once. "
         f"You'll be the administrator, so you can set up projects and invite your team (this trial includes {seats} "
         f"seat{'s' if seats != 1 else ''}).",
         "If the link has expired, use \"Forgot password?\" on the sign-in page."]
        + ([f"To help you look around, we've set up a sample project with a manager login ({info['manager_email']}) and an "
            f"employee login ({info['employee_email']}). Both sign in with the password {DEFAULT_USER_PASSWORD} - "
            "please change it after the first sign-in."] if sample_ok else []),
        button=("Set your password", link),
    )
    out = _out(trial_repo.get_request(db, request_id))
    return TrialApprovedOut(request=out, email_sent=sent, setup_link=None if sent else link, sample_data=sample, sample_data_ok=sample_ok)


def reject(db: Database, request_id: str, approver: dict, *, reason: Optional[str]) -> TrialRequestOut:
    row = _require_pending(db, request_id)
    reason = (reason or "").strip() or None
    trial_repo.mark_rejected(db, request_id, decided_by=approver["id"], reason=reason)
    _send(
        row["email"], "About your Tsheet trial request",
        [f"Hi {row['full_name']},",
         "Thanks for your interest in Tsheet. We aren't able to set up a trial for this request right now."]
        + ([f"Note from our team: {reason}"] if reason else [])
        + ["If you think this is a mistake, just reply to this email."],
    )
    return _out(trial_repo.get_request(db, request_id))


def delete_request(db: Database, request_id: str) -> None:
    """Removes a request that was never approved (spam, duplicates). Approved trials stay as a record."""
    row = trial_repo.get_request(db, request_id)
    if not row:
        raise NotFoundError("Trial request not found.")
    if row["status"] == "approved":
        raise ConflictError("An approved trial can't be deleted — it's the record of an organization and a licence.")
    db.execute_write("DELETE FROM trial_requests WHERE id = ?", (request_id,))

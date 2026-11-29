"""
Auth business logic: local email/password, JWT issuance, and the OAuth
"exchange code -> verified profile" step for Google and Microsoft.

OAuth client IDs/secrets are read from settings (.env) and are placeholders
until real values are supplied — see .env.example. The redirect/callback
plumbing is fully wired so dropping in real credentials is all that's
needed to go live.
"""
import json
import logging
import secrets
import time
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlencode

import httpx
from jose import JWTError, jwt as jose_jwt

from app.core.config import settings
from app.core.password_policy import validate_password_strength
from app.core.security import (
    create_access_token,
    generate_password_reset_token,
    generate_refresh_token,
    hash_opaque_token,
    hash_password,
    hash_refresh_token,
    new_uuid,
    password_reset_token_expiry,
    refresh_token_expiry,
    verify_password,
)
from app.db.database import Database
from app.gateway.errors import AppError, ConflictError, UnauthorizedError
from app.models.auth import TokenPair
from app.models.user import UserOut
from app.repositories import auth_repo, licensing_repo, user_repo
from app.services import mailer

logger = logging.getLogger("tsheet.auth")

# A refresh token that was already rotated away and shows up again is either a second tab racing the first (harmless)
# or a stolen copy (not). A replay this soon after the rotation is treated as the race; later than this it is reuse and
# the whole session is ended.
REUSE_GRACE_SECONDS = 15

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")

MICROSOFT_AUTH_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize"
MICROSOFT_TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
MICROSOFT_USERINFO_URL = "https://graph.microsoft.com/oidc/userinfo"

APPLE_AUTH_URL = "https://appleid.apple.com/auth/authorize"
APPLE_TOKEN_URL = "https://appleid.apple.com/auth/token"
APPLE_KEYS_URL = "https://appleid.apple.com/auth/keys"
APPLE_ISSUER = "https://appleid.apple.com"


def _require_license_seat(db: Database, user: dict) -> None:
    """Real access-control gate, not cosmetic: managers and employees need an
    assigned seat on a registered activation code to log in or refresh their
    session — see licensing_repo.user_has_seat and the Activation Codes page
    that assigns seats. Every ADMIN (superuser or organization admin) is
    exempt: an org admin has to be able to sign in on day one to see the
    license state, buy a license and assign seats to their own people; until
    the license is active the app only shows them that part (License & Seats,
    Buy License, Admin Console)."""
    if user["role"] == "admin":
        return
    if not licensing_repo.user_has_seat(db, user["id"]):
        raise UnauthorizedError(
            "Your account doesn't have an active license seat yet. "
            "Ask your administrator to assign you one from Activation Codes."
        )


def _issue_token_pair(db: Database, user: dict, *, require_seat: bool = True, session_id: Optional[str] = None) -> TokenPair:
    # `require_seat=False` is for brand-new registrations only (see
    # register() below) — a request handler commits or rolls back its
    # whole transaction as one unit (app/db/database.py:get_db), so
    # raising here after user_repo.create_user() would silently delete
    # the account it just created, and a superuser can only assign a seat
    # to a user who already exists. Every other caller (login, refresh,
    # OAuth) keeps the gate on.
    if not user.get("is_active", 1):
        raise UnauthorizedError("This account has been disabled. Contact your administrator.")
    if require_seat:
        _require_license_seat(db, user)
    if session_id is None:
        # A fresh sign-in (password, Google, Microsoft, Apple, registration): only ONE session may be active per person,
        # so every earlier session of this account is ended here. A refresh passes its own session_id and is not
        # affected. This sits after the checks above on purpose: a failed sign-in (wrong password, no license seat,
        # disabled account) never gets this far, so nobody can sign another person out by guessing.
        auth_repo.revoke_all_refresh_tokens_for_user(db, user["id"])
        session_id = new_uuid()
    access_token = create_access_token(user["id"], user["role"], session_id)
    refresh_token = generate_refresh_token()
    auth_repo.store_refresh_token(
        db,
        user_id=user["id"],
        token_hash=hash_refresh_token(refresh_token),
        expires_at=refresh_token_expiry(),
        session_id=session_id,
    )
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserOut(**user),
    )


# ------------------------------- Local auth -------------------------------

def register(db: Database, *, email: str, password: str, full_name: str, role: str = "employee") -> TokenPair:
    if user_repo.get_by_email(db, email):
        raise ConflictError("An account with this email already exists.")
    user = user_repo.create_user(
        db,
        email=email,
        full_name=full_name,
        role=role,
        hashed_password=hash_password(password),
        auth_provider="local",
    )
    # Not seat-gated: this is how a user gets INTO the system in the first
    # place, before a superuser has had any chance to assign them a seat.
    # Every subsequent login/refresh for this account is gated as normal.
    return _issue_token_pair(db, user, require_seat=False)


def login(db: Database, *, email: str, password: str) -> TokenPair:
    user = user_repo.get_by_email(db, email)
    if not user or not user["hashed_password"] or not verify_password(password, user["hashed_password"]):
        raise UnauthorizedError("Invalid email or password.")
    return _issue_token_pair(db, user)


def _as_utc(value) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


def _on_revoked_token_presented(db: Database, stored: dict) -> None:
    """A refresh token that is already revoked was presented. If its sign-in is already over (logout, 'End session', a newer
    sign-in, password reset) that is just a stale browser: nothing to do. If the sign-in is STILL live, the token was
    rotated away and someone is using the old copy: that is reuse, so end the whole session (the real user and whoever has
    the copy are both signed out). A replay within REUSE_GRACE_SECONDS of the rotation is a second tab, not reuse."""
    session_id = stored.get("session_id") or stored["id"]
    if not auth_repo.session_is_live(db, session_id):
        return
    last = auth_repo.session_last_issued(db, session_id)
    if last is not None and (datetime.now(timezone.utc) - _as_utc(last)).total_seconds() <= REUSE_GRACE_SECONDS:
        return
    auth_repo.revoke_session(db, session_id)
    db.commit()  # the request is about to fail with a 401, and a failed request rolls back: persist the revocation first
    logger.warning("Refresh-token reuse detected: session %s of user %s was ended.", session_id, stored.get("user_id"))
    raise UnauthorizedError("Your session was ended for security reasons. Please sign in again.")


def refresh(db: Database, *, refresh_token: str) -> TokenPair:
    token_hash = hash_refresh_token(refresh_token)
    stored = auth_repo.get_refresh_token_any(db, token_hash)
    if not stored:
        raise UnauthorizedError("Invalid or expired refresh token.")
    if stored["revoked"]:
        _on_revoked_token_presented(db, stored)  # raises when this is reuse
        raise UnauthorizedError("Invalid or expired refresh token.")

    expires_at = stored["expires_at"]
    if isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise UnauthorizedError("Invalid or expired refresh token.")

    user = user_repo.get_by_id(db, stored["user_id"])
    if not user:
        raise UnauthorizedError("Account is no longer active.")

    # Rotate: revoke the old token, issue a brand-new pair.
    auth_repo.revoke_refresh_token(db, token_hash)
    return _issue_token_pair(db, user, session_id=stored.get("session_id") or stored["id"])


def logout(db: Database, *, refresh_token: str) -> None:
    auth_repo.revoke_refresh_token(db, hash_refresh_token(refresh_token))


# --------------------------- Forgot / reset password ---------------------------

def _password_reset_link(token: str) -> str:
    """Carried in the URL *fragment* (`#...`), not a query string, for the
    same reason oauth_success_redirect below does: a fragment is never sent
    to any server (ours or an intermediary's) on the next request, so the
    raw token doesn't end up in server access logs, link-scanner prefetches,
    or Referer headers — only the SPA reads it client-side. See
    App.tsx's bootstrap effect, which already handles one fragment-carried
    token flow (OAuth) and is extended to handle this one the same way."""
    return f"{settings.FRONTEND_URL}/#{urlencode({'reset_token': token})}"


def request_password_reset(db: Database, *, email: str) -> None:
    """Always succeeds from the caller's point of view — never raises and
    never reveals whether the email matched an account, an OAuth-only
    account, or nothing at all. That's deliberate: a "no such account"
    response here is a textbook account-enumeration oracle. The router
    returns the same generic message regardless of what happens inside."""
    user = user_repo.get_by_email(db, email)
    if not user or not user.get("hashed_password"):
        # No account, or an OAuth-only account with no local password to
        # reset — silently do nothing rather than letting either fact leak.
        return

    # Invalidate any earlier, still-unused reset link before minting a new
    # one — only the most recently requested link should ever work.
    auth_repo.invalidate_password_reset_tokens_for_user(db, user["id"])

    token = generate_password_reset_token()
    auth_repo.store_password_reset_token(
        db,
        user_id=user["id"],
        token_hash=hash_opaque_token(token),
        expires_at=password_reset_token_expiry(),
    )

    link = _password_reset_link(token)
    minutes = settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
    text_body = (
        f"Hi {user['full_name']},\n\n"
        f"Someone requested a password reset for your {settings.APP_NAME} account. "
        f"If this was you, click the link below to choose a new password. "
        f"This link expires in {minutes} minutes and can only be used once.\n\n"
        f"{link}\n\n"
        "If you didn't request this, you can safely ignore this email — your "
        "password won't be changed."
    )
    try:
        mailer.send_email(
            to_email=user["email"],
            subject=f"Reset your {settings.APP_NAME} password",
            text_body=text_body,
            use_org_sender=False,  # system mail: always from the server's own sender
        )
    except Exception:
        # A broken/misconfigured SMTP server is an ops problem, not the
        # requester's — surfacing it here would also leak "this email is a
        # real account" through a different code path (a 500 vs. the
        # generic success). Log it and still return normally.
        logger.exception("Failed to send password-reset email to a user.")


def reset_password(db: Database, *, token: str, new_password: str) -> None:
    token_hash = hash_opaque_token(token)
    stored = auth_repo.get_password_reset_token(db, token_hash)
    if not stored:
        raise AppError(
            "This reset link is invalid or has already been used.",
            code="INVALID_RESET_TOKEN",
            status_code=400,
        )

    expires_at = stored["expires_at"]
    if isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise AppError(
            "This reset link has expired — request a new one.",
            code="INVALID_RESET_TOKEN",
            status_code=400,
        )

    user = user_repo.get_by_id(db, stored["user_id"])
    if not user:
        raise AppError(
            "This reset link is invalid or has already been used.",
            code="INVALID_RESET_TOKEN",
            status_code=400,
        )

    # Model-level validation already ran (ResetPasswordRequest's field
    # validator); this second call is defense-in-depth for any other future
    # caller of reset_password() that doesn't go through that model.
    validate_password_strength(new_password)

    user_repo.update_password(db, user["id"], hash_password(new_password))
    auth_repo.mark_password_reset_token_used(db, token_hash)
    # A password reset is exactly the moment an attacker's existing
    # sessions (if the account was compromised) should be cut off too —
    # not just the one the reset link came from.
    auth_repo.revoke_all_refresh_tokens_for_user(db, user["id"])


# ------------------------------- OAuth -------------------------------

def oauth_success_redirect(tokens: TokenPair) -> str:
    """
    Google/Microsoft redirect the *browser* straight to our callback URL —
    it's a top-level navigation, not a fetch the SPA can read a JSON body
    from. So instead of returning the token pair as a response body, we
    hand it to the frontend via a URL fragment (`#...`) on a redirect back
    to FRONTEND_URL. A fragment (unlike a query string) is never sent to
    any server on the next request, including ours, so the tokens don't
    end up in server logs — the SPA reads them client-side and clears the
    fragment immediately (see App.tsx's bootstrap effect).
    """
    params = {
        "oauth_access_token": tokens.access_token,
        "oauth_refresh_token": tokens.refresh_token,
    }
    return f"{settings.FRONTEND_URL}/#{urlencode(params)}"


def oauth_error_redirect(message: str) -> str:
    return f"{settings.FRONTEND_URL}/#{urlencode({'oauth_error': message})}"


def google_authorize_url(state: str) -> str:
    params = httpx.QueryParams(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    return f"{GOOGLE_AUTH_URL}?{params}"


def microsoft_authorize_url(state: str) -> str:
    tenant = settings.MICROSOFT_TENANT_ID
    params = httpx.QueryParams(
        {
            "client_id": settings.MICROSOFT_CLIENT_ID,
            "redirect_uri": settings.MICROSOFT_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile User.Read",
            "state": state,
            "response_mode": "query",
        }
    )
    return f"{MICROSOFT_AUTH_URL.format(tenant=tenant)}?{params}"


def _find_or_create_oauth_user(
    db: Database, *, provider: str, provider_user_id: str, email: str, full_name: str
) -> tuple[dict, bool]:
    """Returns (user, created) — `created` tells the caller whether to
    skip the license-seat gate on the token pair this login issues, the
    same reasoning as register()'s require_seat=False: a brand-new
    account can't have been assigned a seat yet, and raising after
    creating it here would roll the whole thing back."""
    existing_link = auth_repo.get_oauth_account(db, provider, provider_user_id)
    if existing_link:
        return user_repo.get_by_id(db, existing_link["user_id"]), False

    user = user_repo.get_by_email(db, email)
    created = False
    if not user:
        user = user_repo.create_user(
            db,
            email=email,
            full_name=full_name,
            role="employee",
            auth_provider=provider,
        )
        created = True
    auth_repo.link_oauth_account(db, user["id"], provider, provider_user_id)
    return user, created


async def google_login(db: Database, *, code: str) -> TokenPair:
    async with httpx.AsyncClient(timeout=10) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            raise UnauthorizedError("Google sign-in failed: could not exchange authorization code.")
        access_token = token_resp.json().get("access_token")

        userinfo_resp = await client.get(
            GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
        )
        if userinfo_resp.status_code != 200:
            raise UnauthorizedError("Google sign-in failed: could not fetch profile.")
        profile = userinfo_resp.json()

    user, created = _find_or_create_oauth_user(
        db,
        provider="google",
        provider_user_id=profile["sub"],
        email=profile["email"],
        full_name=profile.get("name", profile["email"]),
    )
    return _issue_token_pair(db, user, require_seat=not created)


async def google_login_with_id_token(db: Database, *, id_token: str) -> TokenPair:
    """
    Mobile counterpart to google_login: the native Google Sign-In SDK on
    Android performs the sign-in itself and hands the app a Google-issued ID
    token directly, so there's no authorization code or redirect URI to
    exchange here. We verify that token against Google's tokeninfo endpoint
    instead of a local JWKS check, which keeps this dependency-free and
    consistent with how the rest of this module already calls out to
    Google's HTTP endpoints.

    Verification checks three things: the signature/expiry (Google itself
    rejects an invalid or expired token with a non-200 response), the
    audience (`aud` must be *our* OAuth client ID — the same GOOGLE_CLIENT_ID
    the web flow uses, since the mobile app's native Google Sign-In is
    configured with that same client ID as its `webClientId`), and the
    issuer. Without the audience check, an ID token minted for some
    unrelated Google-integrated app could be replayed against this API.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(GOOGLE_TOKENINFO_URL, params={"id_token": id_token})
    if resp.status_code != 200:
        raise UnauthorizedError("Google sign-in failed: invalid or expired token.")
    payload = resp.json()

    if payload.get("aud") != settings.GOOGLE_CLIENT_ID:
        raise UnauthorizedError("Google sign-in failed: token was not issued for this app.")
    if payload.get("iss") not in GOOGLE_ISSUERS:
        raise UnauthorizedError("Google sign-in failed: invalid token issuer.")
    if payload.get("email_verified") not in ("true", True):
        raise UnauthorizedError("Google sign-in failed: email is not verified.")
    if not payload.get("email") or not payload.get("sub"):
        raise UnauthorizedError("Google sign-in failed: incomplete profile.")

    user, created = _find_or_create_oauth_user(
        db,
        provider="google",
        provider_user_id=payload["sub"],
        email=payload["email"],
        full_name=payload.get("name", payload["email"]),
    )
    return _issue_token_pair(db, user, require_seat=not created)


async def microsoft_login(db: Database, *, code: str) -> TokenPair:
    tenant = settings.MICROSOFT_TENANT_ID
    async with httpx.AsyncClient(timeout=10) as client:
        token_resp = await client.post(
            MICROSOFT_TOKEN_URL.format(tenant=tenant),
            data={
                "code": code,
                "client_id": settings.MICROSOFT_CLIENT_ID,
                "client_secret": settings.MICROSOFT_CLIENT_SECRET,
                "redirect_uri": settings.MICROSOFT_REDIRECT_URI,
                "grant_type": "authorization_code",
                "scope": "openid email profile User.Read",
            },
        )
        if token_resp.status_code != 200:
            raise UnauthorizedError("Microsoft sign-in failed: could not exchange authorization code.")
        access_token = token_resp.json().get("access_token")

        userinfo_resp = await client.get(
            MICROSOFT_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
        )
        if userinfo_resp.status_code != 200:
            raise UnauthorizedError("Microsoft sign-in failed: could not fetch profile.")
        profile = userinfo_resp.json()

    user, created = _find_or_create_oauth_user(
        db,
        provider="microsoft",
        provider_user_id=profile["sub"],
        email=profile.get("email") or profile.get("preferred_username"),
        full_name=profile.get("name", profile.get("email", "Microsoft User")),
    )
    return _issue_token_pair(db, user, require_seat=not created)


# ------------------------------- Sign in with Apple -------------------------------
#
# Differences from Google/Microsoft worth knowing:
#  * Apple POSTs the result back (response_mode=form_post, required when asking for name/email), so the callback is a
#    POST route, and it must answer with a 303 so the browser follows up with a GET to the SPA.
#  * The client secret is not a fixed string: it is a short-lived JWT we sign (ES256) with the .p8 key from Apple.
#  * The person's name is only sent the very first time they authorise the app (in the form field `user`).
#  * The email may be a private-relay address (xxxx@privaterelay.appleid.com); that is fine, it is still verified.

_apple_keys_cache: dict = {"keys": None, "at": 0.0}


def apple_configured() -> bool:
    return bool(settings.APPLE_CLIENT_ID and settings.APPLE_TEAM_ID and settings.APPLE_KEY_ID and settings.APPLE_PRIVATE_KEY)


def _apple_private_key() -> str:
    # .env files can't hold a multi-line value, so the key is stored on one line with literal "\n" between lines.
    return settings.APPLE_PRIVATE_KEY.strip().strip('"').replace("\\n", "\n")


def _apple_client_secret() -> str:
    now = int(time.time())
    claims = {"iss": settings.APPLE_TEAM_ID, "iat": now, "exp": now + 300, "aud": APPLE_ISSUER, "sub": settings.APPLE_CLIENT_ID}
    return jose_jwt.encode(claims, _apple_private_key(), algorithm="ES256", headers={"kid": settings.APPLE_KEY_ID})


def _apple_state() -> str:
    """A signed, 10-minute state value: the callback only accepts a state we issued."""
    claims = {"typ": "apple_state", "jti": secrets.token_urlsafe(8), "exp": int(time.time()) + 600}
    return jose_jwt.encode(claims, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def apple_authorize_url() -> str:
    params = httpx.QueryParams(
        {
            "client_id": settings.APPLE_CLIENT_ID,
            "redirect_uri": settings.APPLE_REDIRECT_URI,
            "response_type": "code",
            "response_mode": "form_post",
            "scope": "name email",
            "state": _apple_state(),
        }
    )
    return f"{APPLE_AUTH_URL}?{params}"


async def _apple_public_keys(client: httpx.AsyncClient) -> dict:
    if _apple_keys_cache["keys"] and time.time() - _apple_keys_cache["at"] < 3600:
        return _apple_keys_cache["keys"]
    resp = await client.get(APPLE_KEYS_URL)
    if resp.status_code != 200:
        raise UnauthorizedError("Apple sign-in failed: could not fetch Apple's signing keys.")
    _apple_keys_cache.update(keys=resp.json(), at=time.time())
    return _apple_keys_cache["keys"]


async def apple_login(db: Database, *, code: str, state: str, user_json: str = "") -> TokenPair:
    # 1) the state must be one we issued recently
    try:
        st = jose_jwt.decode(state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        if st.get("typ") != "apple_state":
            raise JWTError("wrong type")
    except JWTError:
        raise UnauthorizedError("Apple sign-in failed: the sign-in session expired. Please try again.")

    # 2) exchange the code (server to server) for the ID token
    async with httpx.AsyncClient(timeout=10) as client:
        token_resp = await client.post(
            APPLE_TOKEN_URL,
            data={
                "client_id": settings.APPLE_CLIENT_ID,
                "client_secret": _apple_client_secret(),
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": settings.APPLE_REDIRECT_URI,
            },
        )
        if token_resp.status_code != 200:
            raise UnauthorizedError("Apple sign-in failed: could not exchange authorization code.")
        id_token = token_resp.json().get("id_token")
        if not id_token:
            raise UnauthorizedError("Apple sign-in failed: no identity returned.")
        keys = await _apple_public_keys(client)

    # 3) verify the ID token: signature (Apple's keys), issuer, audience (our Services ID), expiry
    try:
        claims = jose_jwt.decode(id_token, keys, algorithms=["RS256"], audience=settings.APPLE_CLIENT_ID, issuer=APPLE_ISSUER)
    except JWTError:
        raise UnauthorizedError("Apple sign-in failed: invalid identity token.")
    sub, email = claims.get("sub"), (claims.get("email") or "").strip()
    if not sub:
        raise UnauthorizedError("Apple sign-in failed: incomplete profile.")
    linked = auth_repo.get_oauth_account(db, "apple", sub)
    if not linked:
        if not email:
            raise UnauthorizedError("Apple sign-in failed: Apple didn't share an email address.")
        if claims.get("email_verified") not in ("true", True):
            raise UnauthorizedError("Apple sign-in failed: email is not verified.")

    # 4) name: only present on the first authorisation
    name = ""
    if user_json:
        try:
            n = (json.loads(user_json) or {}).get("name") or {}
            name = f"{n.get('firstName', '')} {n.get('lastName', '')}".strip()
        except (ValueError, AttributeError):
            name = ""

    user, created = _find_or_create_oauth_user(
        db, provider="apple", provider_user_id=sub, email=email, full_name=name or email.split("@")[0] or "Apple user",
    )
    return _issue_token_pair(db, user, require_seat=not created)

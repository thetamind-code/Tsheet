from typing import Iterable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_access_token
from app.db.database import Database, get_db
from app.gateway.errors import FeatureDisabledError, ForbiddenError, UnauthorizedError
from app.repositories import auth_repo, user_repo

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Database = Depends(get_db),
) -> dict:
    if credentials is None:
        raise UnauthorizedError("Missing bearer token.")

    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise UnauthorizedError("Invalid or expired access token.")

    user = user_repo.get_by_id(db, payload["sub"])
    if user is None:
        raise UnauthorizedError("Account no longer exists.")
    # Tokens carry the id of the sign-in they came from; once that session is ended (User Session Management,
    # logout, password reset) they stop working at once instead of at their own expiry.
    sid = payload.get("sid")
    if sid and not auth_repo.session_is_live(db, sid):
        raise UnauthorizedError("Your session was ended. Please sign in again.")
    if not user.get("is_active", 1):
        raise UnauthorizedError("This account has been disabled. Contact your administrator.")
    # The mobile app identifies itself with `X-Client: mobile`; it is only let in when the
    # "mobile_app_access" feature is on for the user's organization.
    if request.headers.get("x-client", "").lower() == "mobile":
        from app.services import feature_service  # local import: feature_service imports repositories only

        if not feature_service.is_feature_enabled(db, "mobile_app_access", user):
            raise FeatureDisabledError("Mobile app access isn't included for your organization.")
    return user


def require_feature(feature_key: str):
    """Dependency factory: `Depends(require_feature("billing"))`, or `dependencies=[...]` on a router.
    Rejects the call with 403 FEATURE_DISABLED when the feature is off for the caller's organization
    (the superuser always passes). Auth itself is still the endpoint's own dependency."""

    def dependency(current_user: dict = Depends(get_current_user), db: Database = Depends(get_db)) -> None:
        from app.services import feature_service

        if not feature_service.is_feature_enabled(db, feature_key, current_user):
            raise FeatureDisabledError("This feature isn't available for your organization.")

    return dependency


def require_roles(*roles: Iterable[str]):
    """Dependency factory: `Depends(require_roles("manager", "admin"))`."""

    def dependency(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user["role"] not in roles:
            raise ForbiddenError("You don't have permission to perform this action.")
        return current_user

    return dependency


def is_superuser(user: dict) -> bool:
    """Plain predicate version of the require_superuser check, for call
    sites that need to branch on superuser status rather than hard-gate
    the whole endpoint (e.g. allowing a PATCH through for every field
    except one that's superuser-exclusive)."""
    return user["role"] == "admin" and bool(user.get("is_superuser"))


def require_superuser(current_user: dict = Depends(get_current_user)) -> dict:
    """Gate for the Superuser landing page and everything on it (pricing,
    manager-role promote/demote, project-manager reassignment). Deliberately
    a separate flag from `role == "admin"` rather than reusing the admin
    role outright — an admin only gets these superuser-only capabilities
    once `is_superuser` is set on their account too."""
    if not is_superuser(current_user):
        raise ForbiddenError("You don't have permission to perform this action.")
    return current_user


def is_admin(user: dict) -> bool:
    """Any admin-role account — the superuser (an admin with `is_superuser`)
    and plain admins alike. Plain admins run the Admin Console and Timesheet
    Setup; only the superuser also has Product Management (licensing, plans,
    activation codes, feature management, branding)."""
    return user["role"] == "admin"


def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    """Gate for the Admin Console and the Timesheet Setup pages behind it —
    open to the superuser and to plain admins. Product Management endpoints
    keep using `require_superuser`."""
    if not is_admin(current_user):
        raise ForbiddenError("You don't have permission to perform this action.")
    return current_user

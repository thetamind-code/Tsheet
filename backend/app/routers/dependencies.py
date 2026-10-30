from typing import Iterable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_access_token
from app.db.database import Database, get_db
from app.gateway.errors import ForbiddenError, UnauthorizedError
from app.repositories import user_repo

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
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
    return user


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

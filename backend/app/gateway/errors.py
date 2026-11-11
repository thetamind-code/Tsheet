"""
Centralized error handling — part of the API gateway layer.

Every error leaving the API, regardless of which router raised it, is
shaped into the same envelope:

    {
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "...",
            "request_id": "..."
        }
    }

This is what a real gateway (Kong, AWS API Gateway, etc.) would normally
normalize at the edge; here it's done centrally in the FastAPI app so the
behavior is identical whether this app sits directly on the internet or
behind such a gateway later.
"""
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings


class AppError(Exception):
    """Base class for domain errors raised anywhere in the app."""

    def __init__(self, message: str, code: str = "APP_ERROR", status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(message, code="NOT_FOUND", status_code=status.HTTP_404_NOT_FOUND)


class ConflictError(AppError):
    def __init__(self, message: str = "Conflict"):
        super().__init__(message, code="CONFLICT", status_code=status.HTTP_409_CONFLICT)


class FeatureDisabledError(AppError):
    """A module that is not part of the customer's plan, or was switched off for their organization."""

    def __init__(self, message: str = "This feature isn't available for your organization."):
        super().__init__(message, code="FEATURE_DISABLED", status_code=status.HTTP_403_FORBIDDEN)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Forbidden"):
        super().__init__(message, code="FORBIDDEN", status_code=status.HTTP_403_FORBIDDEN)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Unauthorized"):
        super().__init__(message, code="UNAUTHORIZED", status_code=status.HTTP_401_UNAUTHORIZED)


def _cors_headers_for(request: Request) -> dict:
    """
    Starlette special-cases a handler registered for the bare `Exception`
    class: it's pulled out of ExceptionMiddleware and run instead by
    ServerErrorMiddleware, which sits OUTSIDE every app.add_middleware()
    middleware — including CORSMiddleware. So a response built by
    unhandled_exception_handler below never passes through CORSMiddleware
    and never gets Access-Control-Allow-Origin, no matter how the
    middleware stack is ordered. The browser then reports the failure as
    "blocked by CORS policy", hiding the real error (whatever actually
    caused the 500) behind a misleading message.
    Every OTHER handler here (AppError, StarletteHTTPException,
    RequestValidationError) is a specific type, so Starlette keeps those in
    ExceptionMiddleware, which IS inside CORSMiddleware — they don't need
    this. Only the catch-all needs headers added by hand.
    """
    origin = request.headers.get("origin")
    if origin and origin in settings.cors_origins_list:
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Credentials": "true",
            "Vary": "Origin",
        }
    return {}


def _envelope(request: Request, code: str, message: str, details=None) -> dict:
    body = {
        "code": code,
        "message": message,
        "request_id": getattr(request.state, "request_id", None),
    }
    if details is not None:
        body["details"] = details
    return {"error": body}


def _readable_validation(errors: list) -> str:
    """Turn Pydantic's error list into one sentence a person can read,
    e.g. "Password: Password must include at least one uppercase letter."
    (The frontend used to receive the raw list and show "[object Object]".)"""
    parts: list[str] = []
    for err in errors:
        msg = str(err.get("msg", "Invalid value"))
        if msg.lower().startswith("value error, "):
            msg = msg[len("value error, "):]
        loc = [str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path") and not isinstance(x, int)]
        field = loc[-1].replace("_", " ").capitalize() if loc else ""
        # Our password-policy messages already name the field, so don't repeat it.
        text = msg if (not field or msg.lower().startswith(field.lower())) else f"{field}: {msg}"
        if text not in parts:
            parts.append(text)
    return " ".join(parts) or "Some of the details you entered are not valid."


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=_envelope(request, exc.code, exc.message))

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(request, "HTTP_ERROR", str(exc.detail)),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        # exc.errors() isn't always JSON-safe as-is: when a field_validator
        # raises a plain ValueError (as app/core/password_policy.py's
        # validators do), Pydantic v2 packs the *actual exception object*
        # into each error dict's ctx.error — json.dumps then blows up with
        # "Object of type ValueError is not JSON serializable" and this
        # handler itself 500s instead of returning the 422 it's supposed
        # to. `msg` already carries the human-readable text, so ctx (only
        # ever useful for locale-aware re-formatting, which this API
        # doesn't do) is dropped rather than serialized.
        errors = [{k: v for k, v in err.items() if k != "ctx"} for err in exc.errors()]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_envelope(request, "VALIDATION_ERROR", _readable_validation(errors), details=errors),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_envelope(request, "INTERNAL_ERROR", "An unexpected error occurred."),
            headers=_cors_headers_for(request),
        )

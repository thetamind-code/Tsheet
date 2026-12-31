"""
Tsheet API — entrypoint.

This app itself acts as the API gateway: every request passes through the
middleware stack below (request id, timing, rate limiting) before being
routed to the domain router that owns it (auth / users / projects /
timesheets / reports / notifications). Each router is written as a
self-contained module so it maps 1:1 onto what would be an independent
microservice if this were ever split up — and so a real edge gateway
(Kong, AWS API Gateway, NGINX) can be dropped in front of this app later
with no code changes, just routing config.
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.gateway.errors import register_exception_handlers
from app.gateway.input_guard import InputGuardMiddleware
from app.gateway.middleware import RateLimitMiddleware, RequestIDMiddleware, TimingMiddleware
from app.routers import assignment_router, billing_router, budget_router, connector_router, task_router, invoice_router, delegation_router, speech_router, organization_router, hierarchy_router, session_router, auth, bill_code_router, branding, holidays, documents_router, org_settings_router, leaves, feature_router, insights_router, licensing, notification_settings_router, email_sender_router, notifications, projects, reports, role_router, setup_assistant_router, timesheets, tour_router, homepage_router, product_settings_router, trial_router, users

_leader_lock = None


def _is_startup_leader() -> bool:
    """True in exactly one worker process of this container (an advisory file lock, held until the process exits)."""
    global _leader_lock
    try:
        import fcntl
        import tempfile

        fh = open(Path(tempfile.gettempdir()) / "tsheet-startup-leader.lock", "w")
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _leader_lock = fh  # keep it open for the life of the process
        return True
    except ImportError:  # Windows: single-process development
        return True
    except OSError:  # another worker already holds it
        return False


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Runs scheduled connector imports in the background (see app/services/connector_schedule.py).
    from app.services import connector_schedule

    from app.services import notification_schedule

    from app.services.rag import ingestion

    # Document ingestion that was waiting when the server last stopped. With several uvicorn workers only ONE
    # of them may resume it, or the same document would be indexed several times.
    if _is_startup_leader():
        ingestion.resume_pending()
    stop = connector_schedule.start()
    stop_notify = notification_schedule.start()
    try:
        yield
    finally:
        if stop:
            stop.set()
        if stop_notify:
            stop_notify.set()


app = FastAPI(
    lifespan=lifespan,
    title=settings.APP_NAME,
    version="1.0.0",
    description="Timesheet management API — auth, projects, timesheets, approvals, reporting.",
)

# --- Gateway middleware stack ---
# Starlette's add_middleware() prepends each call, so the middleware added
# LAST ends up OUTERMOST (closest to the client) at request time. CORS is
# added last here so it wraps literally everything — including whatever
# RequestID/Timing/RateLimit do — and therefore still gets to attach
# Access-Control-Allow-Origin to error responses (500s, rate-limit 429s,
# etc.), not just successful ones. With CORS added first (as it was),
# a raw backend error lost its CORS headers on the way out and the browser
# reported it as a CORS failure instead of showing the real error.
# Added FIRST = innermost: rate limiting and the request id wrap it, and CORS still wraps its error responses.
# It refuses scripts / HTML in JSON bodies and checks project create rules (see app/gateway/input_guard.py).
app.add_middleware(InputGuardMiddleware)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(TimingMiddleware)
app.add_middleware(RateLimitMiddleware, requests_per_minute=settings.RATE_LIMIT_PER_MINUTE)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

register_exception_handlers(app)

API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(users.router, prefix=API_PREFIX)
app.include_router(leaves.router, prefix=API_PREFIX)
app.include_router(holidays.router, prefix=API_PREFIX)
app.include_router(documents_router.router, prefix=API_PREFIX)
app.include_router(org_settings_router.router, prefix=API_PREFIX)
app.include_router(projects.router, prefix=API_PREFIX)
app.include_router(timesheets.router, prefix=API_PREFIX)
app.include_router(reports.router, prefix=API_PREFIX)
app.include_router(notifications.router, prefix=API_PREFIX)
app.include_router(insights_router.router, prefix=API_PREFIX)
app.include_router(notification_settings_router.router, prefix=API_PREFIX)
app.include_router(email_sender_router.router, prefix=API_PREFIX)
app.include_router(licensing.router, prefix=API_PREFIX)
app.include_router(feature_router.router, prefix=API_PREFIX)
app.include_router(feature_router.access_router, prefix=API_PREFIX)
app.include_router(role_router.router, prefix=API_PREFIX)
app.include_router(bill_code_router.router, prefix=API_PREFIX)
app.include_router(assignment_router.router, prefix=API_PREFIX)
app.include_router(delegation_router.router, prefix=API_PREFIX)
app.include_router(billing_router.router, prefix=API_PREFIX)
app.include_router(invoice_router.router, prefix=API_PREFIX)
app.include_router(connector_router.router, prefix=API_PREFIX)
app.include_router(task_router.router, prefix=API_PREFIX)
app.include_router(budget_router.router, prefix=API_PREFIX)
app.include_router(speech_router.router, prefix=API_PREFIX)
app.include_router(hierarchy_router.router, prefix=API_PREFIX)
app.include_router(session_router.router, prefix=API_PREFIX)
app.include_router(organization_router.router, prefix=API_PREFIX)
app.include_router(branding.router, prefix=API_PREFIX)
app.include_router(tour_router.router, prefix=API_PREFIX)
app.include_router(homepage_router.router, prefix=API_PREFIX)
app.include_router(product_settings_router.router, prefix=API_PREFIX)
app.include_router(trial_router.public_router, prefix=API_PREFIX)  # landing-page trial form (public)
app.include_router(trial_router.router, prefix=API_PREFIX)  # superuser: review trial requests
app.include_router(setup_assistant_router.router, prefix=API_PREFIX)  # chat that sets up a project step by step

# Uploaded files (currently just a custom org logo — see
# app/services/branding_service.py). Mounted under the same "/api/v1"
# prefix/origin the frontend already talks to, at a path ("/media") that
# doesn't collide with any router above, so the frontend can build a full
# URL as `${API_BASE}${logo_url}` without needing a second, unversioned
# base URL just for uploaded assets.
Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
app.mount(f"{API_PREFIX}/media", StaticFiles(directory=settings.UPLOAD_DIR), name="media")


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok", "environment": settings.ENVIRONMENT, "db_engine": settings.DB_ENGINE}


@app.get("/", tags=["health"])
def root():
    return {"service": settings.APP_NAME, "docs": "/docs", "api_prefix": API_PREFIX}

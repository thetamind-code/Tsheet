"""
Gateway middleware — the cross-cutting concerns that sit in front of every
domain router (auth, projects, timesheets, ...):

  * RequestIDMiddleware   — stamps every request/response with an id used
                             for log correlation and returned in error bodies.
  * TimingMiddleware       — adds `X-Process-Time-Ms` for observability.
  * RateLimitMiddleware    — simple in-memory fixed-window limiter per
                             client IP. Fine for a single-instance demo;
                             swap for a Redis-backed limiter (or push this
                             concern up to a real gateway like Kong / AWS
                             API Gateway / NGINX) once you run more than
                             one instance.

In production, everything in this file is exactly what a managed API
gateway does at the edge. Keeping it here means the app behaves the same
whether it's deployed directly or behind one.
"""
import time
import uuid
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class TimingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window limiter: N requests per client IP per rolling 60s."""

    def __init__(self, app, requests_per_minute: int = 120):
        super().__init__(app)
        self.limit = requests_per_minute
        self._hits: dict[str, deque] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()
        window = self._hits[client_ip]

        while window and now - window[0] > 60:
            window.popleft()

        if len(window) >= self.limit:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "RATE_LIMITED",
                        "message": "Too many requests. Please slow down.",
                        "request_id": getattr(request.state, "request_id", None),
                    }
                },
                headers={"Retry-After": "60"},
            )

        window.append(now)
        return await call_next(request)

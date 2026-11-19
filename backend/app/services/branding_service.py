"""
App-branding (logo) storage.

Deliberately filesystem-only — no database table. There's exactly one
"current logo" for the whole org at a time, and "a file named logo.<ext>
exists in the branding upload directory" IS that state; no row to keep in
sync with it. Uploading replaces the file, resetting deletes it.

When no custom logo has ever been uploaded, the frontend falls back to its
own bundled default asset (frontend/public/branding/default-logo.png)
without ever asking the backend — see lib/branding.tsx. That also means a
brand-new deployment (or one where this directory hasn't been created yet)
needs no migration or seed step for this feature to work correctly.
"""
import uuid
from pathlib import Path
from typing import Optional

from fastapi import UploadFile

from app.core.config import settings
from app.gateway.errors import AppError

# Content-Type -> file extension. SVG is deliberately included even though
# it's technically "active content" (can carry embedded <script>) — this
# endpoint is superuser-only, the same trust level that already applies to
# activation-code secrets and pricing, so a malicious SVG here isn't a
# meaningfully different risk to accept.
ALLOWED_CONTENT_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
}
LOGO_BASENAME = "logo"          # the App Logo (sidebar, sign-in, landing-page header)
COMPANY_BASENAME = "company"    # the company logo shown as "Powered by" in the landing-page footer


def _branding_dir() -> Path:
    d = Path(settings.UPLOAD_DIR) / "branding"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _existing_logo_file(basename: str = LOGO_BASENAME) -> Optional[Path]:
    matches = sorted(_branding_dir().glob(f"{basename}.*"))
    return matches[0] if matches else None


def get_logo_url(basename: str = LOGO_BASENAME) -> Optional[str]:
    """Relative path the frontend appends to its own API base (see
    lib/branding.tsx) — None means "no custom logo uploaded, use the
    bundled default". The `?v=` query param is the file's own random
    token (see save_logo) so a fresh upload is never served from a
    browser's cache of the previous logo at what would otherwise be the
    same URL."""
    path = _existing_logo_file(basename)
    if not path:
        return None
    return f"/media/branding/{path.name}"


async def save_logo(file: UploadFile, basename: str = LOGO_BASENAME) -> Optional[str]:
    content_type = (file.content_type or "").lower()
    ext = ALLOWED_CONTENT_TYPES.get(content_type)
    if not ext:
        raise AppError(
            "Unsupported image type — upload a PNG, JPEG, WEBP, ICO, or SVG file.",
            code="UNSUPPORTED_LOGO_TYPE",
            status_code=400,
        )

    data = await file.read()
    if not data:
        raise AppError("That file is empty.", code="EMPTY_LOGO_FILE", status_code=400)
    max_bytes = settings.MAX_LOGO_UPLOAD_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise AppError(
            f"That image is too large — the logo must be {settings.MAX_LOGO_UPLOAD_MB}MB or smaller.",
            code="LOGO_TOO_LARGE",
            status_code=400,
        )

    d = _branding_dir()
    # Clear out whatever's there first — only one logo file should ever
    # exist, and a previous upload may have used a different extension.
    for old in d.glob(f"{basename}.*"):
        old.unlink(missing_ok=True)

    # A random token in the filename (not just "logo.png" every time) is
    # what actually busts caching — a browser, CDN, or intermediate proxy
    # that already has "logo.png" cached would otherwise keep serving the
    # old image at that exact URL after a re-upload.
    filename = f"{basename}.{uuid.uuid4().hex[:10]}{ext}"
    (d / filename).write_bytes(data)
    return f"/media/branding/{filename}"


def reset_logo(basename: str = LOGO_BASENAME) -> None:
    for old in _branding_dir().glob(f"{basename}.*"):
        old.unlink(missing_ok=True)

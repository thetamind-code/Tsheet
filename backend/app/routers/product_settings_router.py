"""Product Settings (superuser menu): the landing page's contact email, header/footer links, button and tab
wording, and its header/footer logos. Reading is public (the landing page is shown before sign-in); EVERY change,
including the contact email, is superuser only."""
from fastapi import APIRouter, Depends, File, Response, UploadFile

from app.db.database import Database, get_db
from app.dependencies import require_superuser
from app.gateway import input_guard
from app.gateway.errors import AppError
from app.models.product_settings import LogoUrls, ProductSettings, ProductSettingsOut
from app.repositories import product_settings_repo as repo
from app.services import svg_safety

router = APIRouter(tags=["product-settings"])

MAX_LOGO_BYTES = 1024 * 1024
FILE_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "public, max-age=31536000, immutable",
    "Content-Disposition": "inline",
}


def _bad(msg: str, code: str = "INVALID_PRODUCT_SETTING", status: int = 400) -> AppError:
    return AppError(msg, code=code, status_code=status)


def _slot(slot: str) -> str:
    if slot not in repo.SLOTS:
        raise _bad("Unknown logo.", "NOT_FOUND", 404)
    return slot


def _current(db: Database) -> ProductSettingsOut:
    stored = repo.get_settings(db)
    try:
        settings = ProductSettings(**stored) if stored else ProductSettings()
    except Exception:  # a damaged stored value must never take the landing page down
        settings = ProductSettings()
    vers = repo.logo_versions(db)
    logos = LogoUrls(**{s: f"/public/product-logos/{s}/file?v={vers[s]}" for s in repo.SLOTS if s in vers})
    return ProductSettingsOut(settings=settings, logos=logos)


# ---- public ---------------------------------------------------------------
@router.get("/public/product-settings", response_model=ProductSettingsOut)
def public_settings(db: Database = Depends(get_db)):
    return _current(db)


@router.get("/public/product-logos/{slot}/file")
def public_logo(slot: str, db: Database = Depends(get_db)):
    f = repo.get_logo(db, _slot(slot))
    if not f:
        raise _bad("Not found.", "NOT_FOUND", 404)
    return Response(content=bytes(f["data"]), media_type=f["content_type"], headers=FILE_HEADERS)


# ---- superuser only -------------------------------------------------------
@router.get("/product-settings", response_model=ProductSettingsOut)
def get_settings(_: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return _current(db)


@router.put("/product-settings", response_model=ProductSettingsOut)
def save_settings(body: ProductSettings, user: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    texts = [("contact_email", body.contact_email), ("login_label", body.login_label), ("cta_label", body.cta_label),
             ("web_tab_label", body.web_tab_label), ("mobile_tab_label", body.mobile_tab_label), ("gallery_title", body.gallery_title)]
    for lk in (*body.header_links, *body.footer_links):
        texts.append(("link_label", lk.label))
    for key, val in texts:
        problem = input_guard.check_text(key, val)
        if problem:
            raise _bad(problem)
    repo.save_settings(db, body.model_dump(), user.get("id"))
    return _current(db)


@router.post("/product-settings/logo/{slot}", response_model=ProductSettingsOut)
async def upload_logo(slot: str, file: UploadFile = File(...), _: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    _slot(slot)
    data = await file.read()
    if not data:
        raise _bad("That file is empty.")
    if len(data) > MAX_LOGO_BYTES:
        raise _bad("That logo is too large (1 MB maximum).")
    try:
        ctype = svg_safety.sniff_image(data)
        if ctype == "image/svg+xml":
            svg_safety.check_svg(data)
    except svg_safety.UnsafeSvg as e:
        raise _bad(str(e), "UNSAFE_LOGO")
    repo.set_logo(db, slot, ctype, data)
    return _current(db)


@router.delete("/product-settings/logo/{slot}", response_model=ProductSettingsOut)
def remove_logo(slot: str, _: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    repo.delete_logo(db, _slot(slot))
    return _current(db)

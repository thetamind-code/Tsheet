"""Home-page gallery ("See Tsheet in action"). The list and the files are public (the marketing page is shown
before sign-in); everything that changes them is superuser only."""
from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import ValidationError

from app.db.database import Database, get_db
from app.dependencies import require_superuser
from app.gateway import input_guard
from app.gateway.errors import AppError
from app.models.homepage import GalleryItemOut, GalleryMetaIn, GalleryOrderIn
from app.repositories import homepage_repo as repo
from app.services import svg_safety

router = APIRouter(tags=["homepage"])

MAX_RASTER_BYTES = 3 * 1024 * 1024
# The browser may show the file in an <img>, but if someone opens its URL directly nothing in it can run.
FILE_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "public, max-age=31536000, immutable",
    "Content-Disposition": "inline",
}


def _out(r: dict) -> GalleryItemOut:
    return GalleryItemOut(**r, url=f"/public/homepage-gallery/{r['id']}/file?v={r['version']}")


def _bad(msg: str, code: str = "INVALID_GALLERY_ITEM", status: int = 400) -> AppError:
    return AppError(msg, code=code, status_code=status)


def _screen_text(label: str, alt: str) -> None:
    # Multipart forms are not covered by the JSON input guard, so check the words here too.
    for key, val in (("title", label), ("alt", alt)):
        problem = input_guard.check_text(key, val)
        if problem:
            raise _bad(problem)


async def _read_image(file: UploadFile) -> tuple[str, bytes]:
    data = await file.read()
    if not data:
        raise _bad("That file is empty.")
    if len(data) > svg_safety.MAX_SVG_BYTES:
        raise _bad("That image is too large (3 MB maximum).")
    try:
        ctype = svg_safety.sniff_image(data)
        if ctype == "image/svg+xml":
            svg_safety.check_svg(data)
    except svg_safety.UnsafeSvg as e:
        raise _bad(str(e), "UNSAFE_GALLERY_IMAGE")
    return ctype, data


# ---- public ---------------------------------------------------------------
@router.get("/public/homepage-gallery", response_model=list[GalleryItemOut])
def public_list(db: Database = Depends(get_db)):
    return [_out(r) for r in repo.list_items(db, only_enabled=True)]


@router.get("/public/homepage-gallery/{item_id}/file")
def public_file(item_id: str, db: Database = Depends(get_db)):
    f = repo.get_file(db, item_id)
    if not f:
        raise _bad("Not found.", "NOT_FOUND", 404)
    data = f["data"]
    return Response(content=bytes(data), media_type=f["content_type"], headers=FILE_HEADERS)


# ---- superuser ------------------------------------------------------------
@router.get("/homepage-gallery", response_model=list[GalleryItemOut])
def admin_list(_: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    return [_out(r) for r in repo.list_items(db)]


@router.post("/homepage-gallery", response_model=GalleryItemOut)
async def create_item(
    file: UploadFile = File(...),
    label: str = Form(...),
    alt: str = Form(""),
    frame: str = Form("browser"),
    enabled: bool = Form(True),
    _: dict = Depends(require_superuser),
    db: Database = Depends(get_db),
):
    try:
        meta = GalleryMetaIn(label=label, alt=alt, frame=frame, enabled=enabled)
    except ValidationError:
        # Form fields aren't validated by FastAPI the way a JSON body is, so say what's wrong in plain words.
        raise _bad("Give the image a label (up to 40 characters) and choose a browser or phone frame.")
    _screen_text(meta.label, meta.alt)
    if repo.count(db) >= repo.MAX_ITEMS:
        raise _bad(f"The gallery can hold {repo.MAX_ITEMS} images. Remove one first.")
    ctype, data = await _read_image(file)
    item_id = repo.create(db, meta.label, meta.alt, meta.frame, meta.enabled, ctype, data)
    return _out(repo.get_item(db, item_id))


@router.put("/homepage-gallery/order", response_model=list[GalleryItemOut])
def set_order(body: GalleryOrderIn, _: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    existing = {r["id"] for r in repo.list_items(db)}
    if set(body.ids) != existing or len(body.ids) != len(existing):
        raise _bad("The order must list every gallery image exactly once.")
    repo.set_order(db, body.ids)
    return [_out(r) for r in repo.list_items(db)]


@router.put("/homepage-gallery/{item_id}", response_model=GalleryItemOut)
def update_item(item_id: str, body: GalleryMetaIn, _: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    if not repo.get_item(db, item_id):
        raise _bad("Not found.", "NOT_FOUND", 404)
    _screen_text(body.label, body.alt)
    repo.update_meta(db, item_id, body.label, body.alt, body.frame, body.enabled)
    return _out(repo.get_item(db, item_id))


@router.post("/homepage-gallery/{item_id}/file", response_model=GalleryItemOut)
async def replace_item_file(item_id: str, file: UploadFile = File(...), _: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    if not repo.get_item(db, item_id):
        raise _bad("Not found.", "NOT_FOUND", 404)
    ctype, data = await _read_image(file)
    repo.replace_file(db, item_id, ctype, data)
    return _out(repo.get_item(db, item_id))


@router.delete("/homepage-gallery/{item_id}", status_code=204)
def delete_item(item_id: str, _: dict = Depends(require_superuser), db: Database = Depends(get_db)):
    repo.delete(db, item_id)
    return Response(status_code=204)

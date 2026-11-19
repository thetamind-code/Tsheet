"""App branding (logo) — see app/services/branding_service.py for the
filesystem-only storage model this router exposes."""
from fastapi import APIRouter, Depends, File, UploadFile

from app.dependencies import require_superuser
from app.models.branding import BrandingOut
from app.services import branding_service

router = APIRouter(prefix="/branding", tags=["branding"])


def _out() -> BrandingOut:
    return BrandingOut(
        logo_url=branding_service.get_logo_url(),
        company_logo_url=branding_service.get_logo_url(branding_service.COMPANY_BASENAME),
    )


@router.get("", response_model=BrandingOut)
def get_branding():
    """Public — deliberately no auth dependency. The login screen (and the
    forgot/reset-password screens) need to show the org's current logo
    before anyone has signed in."""
    return _out()


@router.post("/logo", response_model=BrandingOut)
async def upload_logo(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_superuser),
):
    await branding_service.save_logo(file)
    return _out()


@router.delete("/logo", response_model=BrandingOut)
def delete_logo(current_user: dict = Depends(require_superuser)):
    branding_service.reset_logo()
    return _out()


@router.post("/company-logo", response_model=BrandingOut)
async def upload_company_logo(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_superuser),
):
    await branding_service.save_logo(file, branding_service.COMPANY_BASENAME)
    return _out()


@router.delete("/company-logo", response_model=BrandingOut)
def delete_company_logo(current_user: dict = Depends(require_superuser)):
    branding_service.reset_logo(branding_service.COMPANY_BASENAME)
    return _out()

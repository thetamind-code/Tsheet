from typing import Optional

from pydantic import BaseModel


class BrandingOut(BaseModel):
    # None means "no custom logo uploaded — use the frontend's bundled
    # default". A relative path (e.g. "/media/branding/logo.a1b2c3.png")
    # otherwise, which the frontend appends to its own API origin.
    logo_url: Optional[str] = None
    # The company logo ("Powered by ..." in the landing-page footer). None = not set, the footer shows no company logo.
    company_logo_url: Optional[str] = None

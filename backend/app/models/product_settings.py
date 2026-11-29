"""Product Settings: what a superuser can configure on the public landing page - the contact email, the header and
footer links, the button/tab wording. Logos are separate files (see product_settings_repo)."""
import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator

_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
# In-page anchors, site paths, http(s), mailto and tel only. Never javascript:, data:, vbscript: or anything else.
_HREF = re.compile(r"^(#[\w\-]{1,60}|/(?!/)[^\s<>\"']{0,280}|https?://[^\s<>\"']{3,290}|mailto:[^\s<>\"']{3,200}|tel:[+\d\-\s()]{3,30})$", re.I)
_BAD_TEXT = re.compile(r"[<>]")


def _text(v: str, label: str, max_len: int, required: bool = True) -> str:
    v = " ".join((v or "").split())
    if required and not v:
        raise ValueError(f"{label} can't be empty.")
    if len(v) > max_len:
        raise ValueError(f"{label} must be {max_len} characters or fewer.")
    if _BAD_TEXT.search(v):
        raise ValueError(f"{label} can't contain < or >.")
    return v


class NavLink(BaseModel):
    label: str
    href: str
    enabled: bool = True
    new_tab: bool = False

    @field_validator("label")
    @classmethod
    def _label(cls, v):
        return _text(v, "Link name", 30)

    @field_validator("href")
    @classmethod
    def _href(cls, v):
        v = (v or "").strip()
        if not _HREF.match(v):
            raise ValueError("A link must be an in-page anchor (#features), a path (/pricing), a web address (https://...), mailto: or tel:.")
        return v


DEFAULT_HEADER_LINKS = [
    {"label": "Features", "href": "#features", "enabled": True, "new_tab": False},
    {"label": "How it works", "href": "#how-it-works", "enabled": True, "new_tab": False},
    {"label": "Product tour", "href": "#screenshots", "enabled": True, "new_tab": False},
]


DEFAULT_APP_URL = "https://tsheet.thetamindlabs.com"
# https only (http is allowed just for a local dev server); a bare address, no login details, no spaces.
_APP_URL = re.compile(r"^(https://[A-Za-z0-9.\-]+(:\d{1,5})?|http://(localhost|127\.0\.0\.1)(:\d{1,5})?)(/[^\s<>\"'@?#]*)?$", re.I)


class ProductSettings(BaseModel):
    contact_email: str = "contact@thetamindlabs.com"
    app_url: str = DEFAULT_APP_URL
    header_links: list[NavLink] = Field(default_factory=lambda: [NavLink(**l) for l in DEFAULT_HEADER_LINKS], max_length=8)
    footer_links: list[NavLink] = Field(default_factory=list, max_length=8)
    login_label: str = "Log in"
    cta_label: str = "Try for free"
    web_tab_label: str = "Web"
    mobile_tab_label: str = "Mobile"
    gallery_title: str = "See Tsheet in action"

    @field_validator("app_url")
    @classmethod
    def _app_url(cls, v):
        v = (v or "").strip().rstrip("/")
        if len(v) > 200 or not _APP_URL.match(v):
            raise ValueError("Enter the application address, for example https://tsheet.yourcompany.com")
        return v

    @field_validator("contact_email")
    @classmethod
    def _email(cls, v):
        v = (v or "").strip()
        if len(v) > 254 or not _EMAIL.match(v):
            raise ValueError("Enter a valid contact email address.")
        return v

    @field_validator("login_label", "cta_label", "web_tab_label", "mobile_tab_label")
    @classmethod
    def _short(cls, v):
        return _text(v, "This label", 24)

    @field_validator("gallery_title")
    @classmethod
    def _title(cls, v):
        return _text(v, "The gallery title", 60)


class LogoUrls(BaseModel):
    header: Optional[str] = None
    footer: Optional[str] = None


class ProductSettingsOut(BaseModel):
    settings: ProductSettings
    logos: LogoUrls

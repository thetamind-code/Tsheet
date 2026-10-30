"""Models for the admin notification settings (which notifications are on, per organization or for everyone)."""
from typing import Optional

from pydantic import BaseModel, Field


class NotificationParamOut(BaseModel):
    key: str
    label: str
    value: int
    default: int
    min: int
    max: int
    unit: str = ""


class NotificationSettingOut(BaseModel):
    type_key: str
    name: str
    description: str
    category: str
    audience: str
    enabled: bool
    email_enabled: bool
    default_enabled: bool
    params: list[NotificationParamOut] = []
    # True when this scope has its own setting (an organization overriding the global default, or the
    # global default itself having been changed); False = the built-in default applies.
    customized: bool = False
    # For an organization scope: the global default it would fall back to.
    inherited_enabled: Optional[bool] = None


class NotificationScopeOut(BaseModel):
    id: str  # "global" or an organization id
    name: str


class NotificationSettingsOut(BaseModel):
    scope: str
    scope_name: str
    can_change_scope: bool
    scopes: list[NotificationScopeOut]
    settings: list[NotificationSettingOut]


class NotificationSettingUpdate(BaseModel):
    enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None
    params: Optional[dict[str, int]] = Field(default=None, description="Parameter key -> value (clamped to its range).")


class RunChecksOut(BaseModel):
    created: dict[str, int]

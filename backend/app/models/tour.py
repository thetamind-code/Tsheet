"""Product tour: steps a superuser builds per role, and each user's on/off switch."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

TourRole = Literal["admin", "manager", "employee"]


class TourStepIn(BaseModel):
    # `target` is the id of a sidebar item (data-tour="..."); empty = a centred welcome step.
    target: str = Field(default="", max_length=60, pattern=r"^[a-z0-9_-]*$")
    title: str = Field(min_length=1, max_length=120)
    message: str = Field(default="", max_length=600)
    # A field inside a page: `page` is the page id, `selector` a CSS selector picked by the superuser.
    # Only characters a picked selector can contain are accepted; it is used by the browser's
    # querySelector only (never in SQL or markup).
    page: str = Field(default="", max_length=60, pattern=r"^[a-z0-9_-]*$")
    selector: str = Field(default="", max_length=300, pattern=r"^[A-Za-z0-9_\-\s.#\[\]=\":>()]*$")
    enabled: bool = True  # a switched-off step stays in the builder but users never see it

    @field_validator("title", "message", mode="before")
    @classmethod
    def _strip(cls, v):
        # Strip first so a whitespace-only title fails min_length instead of saving as "".
        return v.strip() if isinstance(v, str) else v


class TourStepOut(TourStepIn):
    id: str
    position: int


class TourConfigIn(BaseModel):
    enabled: bool = True
    steps: list[TourStepIn] = Field(default_factory=list, max_length=30)


class TourConfigOut(BaseModel):
    role: TourRole
    enabled: bool
    steps: list[TourStepOut]
    updated_at: Optional[str] = None


class TourMine(BaseModel):
    show: bool  # the tour to run right now (role tour on, user switch on, has steps)
    user_enabled: bool  # the user's own switch in their profile
    role: str
    steps: list[TourStepOut]


class TourPreferenceIn(BaseModel):
    enabled: bool

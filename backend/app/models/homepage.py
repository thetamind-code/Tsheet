from typing import Literal

from pydantic import BaseModel, Field, field_validator

Frame = Literal["browser", "phone"]


class GalleryMetaIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    alt: str = Field(default="", max_length=200)
    frame: Frame = "browser"
    enabled: bool = True

    @field_validator("label", "alt", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class GalleryItemOut(BaseModel):
    id: str
    position: int
    label: str
    alt: str
    frame: Frame
    enabled: bool
    content_type: str
    version: str
    url: str  # relative to the API base; includes ?v= so a replaced file is never served from cache


class GalleryOrderIn(BaseModel):
    ids: list[str] = Field(max_length=20)

"""/api/v1/settings — UI settings, current caption style, saved caption styles and UI themes.

Style / theme bodies are stored as JSON objects. The frontend validates them with its own
Zod schemas when reading (invalid values fall back to defaults), so the server only checks
the shape (object) and size here.
"""

import json
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_JSON_BYTES = 32 * 1024


def _bounded_object(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is not None and len(json.dumps(value, ensure_ascii=False).encode()) > MAX_JSON_BYTES:
        raise ValueError(f"설정 데이터가 너무 커요 (최대 {MAX_JSON_BYTES // 1024}KB).")
    return value


class SavedStyleOut(BaseModel):
    id: uuid.UUID
    local_id: str | None
    name: str
    style: dict[str, Any]
    updated_at: datetime


class ThemeOut(BaseModel):
    id: uuid.UUID
    local_id: str | None
    name: str
    theme: dict[str, Any]
    updated_at: datetime


class SettingsOut(BaseModel):
    ui_settings: dict[str, Any]
    caption_style: dict[str, Any] | None
    active_theme_ref: str | None
    # 0 = nothing saved on the server yet.
    revision: int
    caption_styles: list[SavedStyleOut]
    themes: list[ThemeOut]


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_revision: int = Field(ge=0)
    ui_settings: dict[str, Any] | None = None
    caption_style: dict[str, Any] | None = None
    active_theme_ref: str | None = Field(default=None, max_length=64)

    @field_validator("ui_settings", "caption_style")
    @classmethod
    def _size(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _bounded_object(value)


class SavedStyleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=40)
    style: dict[str, Any]

    @field_validator("style")
    @classmethod
    def _size(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _bounded_object(value)


class ThemeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=40)
    theme: dict[str, Any]

    @field_validator("theme")
    @classmethod
    def _size(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _bounded_object(value)

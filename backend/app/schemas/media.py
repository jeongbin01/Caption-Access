"""/api/v1 media bodies."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

MediaKind = Literal["audio", "video"]


class MediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None
    kind: MediaKind
    status: str
    original_filename: str | None
    mime_type: str
    size_bytes: int
    sha256: str | None
    created_at: datetime
    expires_at: datetime


class MediaList(BaseModel):
    items: list[MediaOut]


class DownloadUrl(BaseModel):
    url: str
    expires_in: int

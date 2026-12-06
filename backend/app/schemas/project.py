"""Projects, caption tracks and cues — API contract.

Times are SECONDS (float, millisecond precision) as in the frontend `Cue` type; the
database stores integer milliseconds. Conversion happens only here (`to_ms` / `to_seconds`).
`text` is the raw caption text: no [brackets], ♪ marks or speaker labels.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CueKind = Literal["dialogue", "effect", "music"]
TrackSource = Literal["manual", "import", "ai", "translation"]

MAX_SECONDS = 24 * 60 * 60  # 24h — far beyond any caption file, well inside int4 ms
MAX_CUES_PER_TRACK = 20_000
LANGUAGE_PATTERN = r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$"


def to_ms(seconds: float) -> int:
    return round(seconds * 1000)


def to_seconds(ms: int) -> float:
    return ms / 1000


class CueIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1, max_length=64)
    start: float = Field(ge=0, le=MAX_SECONDS, description="초(second)")
    end: float = Field(gt=0, le=MAX_SECONDS, description="초(second), start보다 커야 함")
    kind: CueKind
    speaker: str | None = Field(default=None, max_length=20)
    text: str = Field(default="", max_length=2000)

    @field_validator("speaker")
    @classmethod
    def _blank_speaker(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None

    @model_validator(mode="after")
    def _order(self) -> "CueIn":
        if to_ms(self.end) <= to_ms(self.start):
            raise ValueError("자막 종료 시간은 시작 시간보다 늦어야 해요.")
        return self


class CueOut(BaseModel):
    id: str
    start: float
    end: float
    kind: CueKind
    speaker: str | None = None
    text: str


def _unique_ids(cues: list[CueIn]) -> list[CueIn]:
    seen: set[str] = set()
    for cue in cues:
        if cue.id in seen:
            raise ValueError(f"같은 자막 ID가 두 번 있어요: {cue.id}")
        seen.add(cue.id)
    return cues


CueList = Annotated[list[CueIn], Field(max_length=MAX_CUES_PER_TRACK)]


# --- media metadata (the video file itself is never uploaded here) ---
class DemoMedia(BaseModel):
    kind: Literal["demo"]
    id: str = Field(min_length=1, max_length=64)


class LocalMedia(BaseModel):
    kind: Literal["local"]
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0)


class NoMedia(BaseModel):
    kind: Literal["none"]


ProjectMedia = Annotated[DemoMedia | LocalMedia | NoMedia, Field(discriminator="kind")]


# --- projects ---
class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Client-generated UUID (keeps /studio/{id} stable). Re-sending the same id is idempotent.
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=60)
    language: str = Field(default="ko", pattern=LANGUAGE_PATTERN, max_length=16)
    media: ProjectMedia = Field(default_factory=lambda: NoMedia(kind="none"))
    # Browser-side id when migrating a local project.
    local_id: str | None = Field(default=None, min_length=1, max_length=64)
    cues: CueList = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        return _trim_title(value)

    @field_validator("cues")
    @classmethod
    def _cues_unique(cls, value: list[CueIn]) -> list[CueIn]:
        return _unique_ids(value)


def _trim_title(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("제목을 입력해 주세요.")
    return value


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_revision: int = Field(ge=1, description="불러온 시점의 revision. 다르면 409")
    title: str | None = Field(default=None, min_length=1, max_length=60)
    language: str | None = Field(default=None, pattern=LANGUAGE_PATTERN, max_length=16)
    media: ProjectMedia | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        return None if value is None else _trim_title(value)


class ProjectOut(BaseModel):
    id: uuid.UUID
    title: str
    language: str
    media: ProjectMedia
    local_id: str | None
    revision: int
    created_at: datetime
    updated_at: datetime
    primary_track_id: uuid.UUID | None
    cue_count: int


class TrackOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    language: str
    label: str
    is_primary: bool
    source: TrackSource
    revision: int
    cue_count: int
    created_at: datetime
    updated_at: datetime


class TrackWithCues(TrackOut):
    cues: list[CueOut]


class ProjectDetail(ProjectOut):
    """A project with its primary track's cues — everything the studio needs to open it."""

    primary_track: TrackWithCues | None


class ProjectList(BaseModel):
    items: list[ProjectOut]
    total: int


# --- tracks & cues ---
class TrackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str = Field(pattern=LANGUAGE_PATTERN, max_length=16)
    label: str = Field(min_length=1, max_length=40)
    source: TrackSource = "manual"
    cues: CueList = Field(default_factory=list)

    @field_validator("cues")
    @classmethod
    def _cues_unique(cls, value: list[CueIn]) -> list[CueIn]:
        return _unique_ids(value)


class TrackCues(BaseModel):
    track_id: uuid.UUID
    revision: int
    cues: list[CueOut]


class CuesReplace(BaseModel):
    """Saves the whole track: afterwards it holds exactly these cues."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["replace"]
    base_revision: int = Field(ge=1)
    cues: CueList

    @field_validator("cues")
    @classmethod
    def _cues_unique(cls, value: list[CueIn]) -> list[CueIn]:
        return _unique_ids(value)


class CuesPatch(BaseModel):
    """Saves only what changed: upsert by cue id, delete by cue id."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["patch"]
    base_revision: int = Field(ge=1)
    upsert: CueList = Field(default_factory=list)
    delete: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=64)]], Field(max_length=MAX_CUES_PER_TRACK)
    ] = Field(default_factory=list)

    @model_validator(mode="after")
    def _disjoint(self) -> "CuesPatch":
        _unique_ids(self.upsert)
        both = {c.id for c in self.upsert} & set(self.delete)
        if both:
            raise ValueError(f"같은 자막을 저장하면서 삭제할 수 없어요: {sorted(both)[:3]}")
        return self


CuesSave = Annotated[CuesReplace | CuesPatch, Field(discriminator="mode")]


class CuesSaveResult(BaseModel):
    track_id: uuid.UUID
    revision: int
    cue_count: int
    updated_at: datetime

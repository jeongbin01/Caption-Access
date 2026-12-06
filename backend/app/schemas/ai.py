"""/api/v1 AI job bodies. Statuses and features match the frontend `lib/ai/types.ts`."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.ai.stages import current_stage

AiFeature = Literal[
    "transcription", "translation", "diarization", "sound-description", "music-description", "correction", "sync"
]
JobStatus = Literal[
    "awaiting-consent", "uploading", "queued", "processing", "needs-review", "completed", "failed", "canceled"
]
LANGUAGE_PATTERN = r"^(auto|[a-z]{2,3}(-[A-Z]{2})?)$"


class AiJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    media_id: uuid.UUID
    features: list[AiFeature] = Field(min_length=1, max_length=7)
    source_language: str = Field("auto", pattern=LANGUAGE_PATTERN, max_length=16)
    target_languages: list[str] = Field(default_factory=list, max_length=10)
    # Same key twice -> the same job (safe to resend after a network error).
    idempotency_key: str | None = Field(None, min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")


class AiJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    media_asset_id: uuid.UUID | None
    features: list[AiFeature]
    source_language: str
    target_languages: list[str]
    status: JobStatus
    # Real progress reported by the worker (0-1); null when not measurable.
    progress: float | None
    error_code: str | None
    error_message: str | None
    attempts: int
    max_attempts: int
    billed_seconds: int | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def stage(self) -> str | None:
        """Stage a running job is in, derived from its real progress (app.ai.stages)."""
        return current_stage(self.status, list(self.features), self.progress)


class AiJobList(BaseModel):
    items: list[AiJobOut]


class AiFeatureStatus(BaseModel):
    id: AiFeature
    # True only when the feature can actually run now (provider installed and pipeline built).
    ready: bool


class AiServiceStatus(BaseModel):
    available: bool
    provider: str | None
    features: list[AiFeatureStatus]
    max_media_seconds: int


class AiUsageOut(BaseModel):
    period_month: date
    reserved_seconds: int
    settled_seconds: int
    # Null: no monthly limit is configured yet.
    limit_seconds: int | None


class AiJobResultOut(BaseModel):
    """A proposal waiting for review. `items` are cues in seconds; nothing is applied yet."""

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="before")
    @classmethod
    def _from_row(cls, row: Any) -> Any:
        if isinstance(row, dict):
            return row
        payload = row.payload
        # Payload is {"cues": [...], "stages": {...}}; results stored before stages existed are a bare list.
        cues, stages = (
            (payload.get("cues", []), payload.get("stages", {})) if isinstance(payload, dict) else (payload, {})
        )
        extra = payload if isinstance(payload, dict) else {}
        return {
            "captions": extra.get("captions") or [], "quality": extra.get("quality"), "summary": extra.get("summary"),
            "review": extra.get("review") or {"applied": [], "discarded": []},
            "id": row.id, "job_id": row.job_id, "kind": row.kind, "language": row.language, "items": cues,
            "stages": stages, "partial": any(s.get("status") != "ok" for s in stages.values()),
            "item_count": row.item_count, "provider": row.provider, "model": row.model,
            "applied_at": row.applied_at, "discarded_at": row.discarded_at, "created_at": row.created_at,
        }  # fmt: skip

    id: uuid.UUID
    job_id: uuid.UUID
    kind: str
    language: str | None
    items: list[dict[str, Any]]
    # Per stage: {"status": "ok"|"failed", "provider", "model", "error_code", "message", ...}.
    stages: dict[str, dict[str, Any]] = Field(default_factory=dict)
    # True when an optional stage failed but the speech captions were kept.
    partial: bool = False
    item_count: int
    # Fused CC captions (app.ai.fusion) with per-cue `issues`; empty for results saved before STEP 05.
    captions: list[dict[str, Any]] = Field(default_factory=list)
    # Quality check summary (app.ai.caption_quality) and counts per kind / speakers / review / result.
    quality: dict[str, Any] | None = None
    summary: dict[str, Any] | None = None
    # Caption ids the user applied to the project / discarded (POST .../result/decisions).
    review: dict[str, list[str]] = Field(default_factory=lambda: {"applied": [], "discarded": []})
    provider: str
    model: str
    applied_at: datetime | None
    discarded_at: datetime | None
    created_at: datetime


class AiResultDecisions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applied: list[str] = Field(default_factory=list, max_length=20000)
    discarded: list[str] = Field(default_factory=list, max_length=20000)
    reset: list[str] = Field(default_factory=list, max_length=20000)

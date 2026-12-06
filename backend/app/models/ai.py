"""AI jobs, their proposed results, and usage accounting.

Statuses match the frontend `CaptionJobStatus`. Results are proposals: they never
touch caption_cues until the user applies them.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    REAL,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._types import created_at, updated_at, uuid_pk

AI_FEATURES = (
    "transcription",
    "translation",
    "diarization",
    "sound-description",
    "music-description",
    "correction",
    "sync",
)
JOB_STATUSES = (
    "awaiting-consent",
    "uploading",
    "queued",
    "processing",
    "needs-review",
    "completed",
    "failed",
    "canceled",
)
ACTIVE_JOB_STATUSES = ("awaiting-consent", "uploading", "queued", "processing")
RESULT_KINDS = ("cues", "translation", "correction", "sync")
USAGE_STATUSES = ("reserved", "settled", "released")

_features_sql = ",".join(f"'{f}'" for f in AI_FEATURES)
_active_sql = ",".join(f"'{s}'" for s in ACTIVE_JOB_STATUSES)


class AiJob(Base):
    __tablename__ = "ai_jobs"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_ai_jobs_id_owner"),
        UniqueConstraint("owner_id", "idempotency_key", name="uq_ai_jobs_owner_idempotency"),
        ForeignKeyConstraint(
            ["project_id", "owner_id"],
            ["projects.id", "projects.owner_id"],
            ondelete="CASCADE",
            name="fk_ai_jobs_project",
        ),
        CheckConstraint(
            f"cardinality(features) between 1 and 7 and features <@ array[{_features_sql}]::text[]", name="features"
        ),
        CheckConstraint("cardinality(target_languages) <= 10", name="targets"),
        CheckConstraint("char_length(source_language) between 1 and 16", name="source_language"),
        CheckConstraint(f"status in {JOB_STATUSES}", name="status"),
        CheckConstraint("progress is null or (progress >= 0 and progress <= 1)", name="progress"),
        CheckConstraint("status <> 'failed' or error_code is not null", name="failed_has_error"),
        CheckConstraint("error_code is null or char_length(error_code) between 1 and 64", name="error_code"),
        CheckConstraint("attempts >= 0 and max_attempts between 1 and 10", name="attempts"),
        CheckConstraint(
            "idempotency_key is null or char_length(idempotency_key) between 8 and 128", name="idempotency"
        ),
        CheckConstraint("billed_seconds is null or billed_seconds >= 0", name="billed"),
        Index("ix_ai_jobs_owner_created", "owner_id", text("created_at desc")),
        # Duplicate prevention: one running job per project.
        Index(
            "uq_ai_jobs_one_active_per_project",
            "project_id",
            unique=True,
            postgresql_where=text(f"status in ({_active_sql})"),
        ),
        # Worker recovery: find running jobs whose heartbeat stopped.
        Index(
            "ix_ai_jobs_running_heartbeat", "heartbeat_at", postgresql_where=text("status in ('queued','processing')")
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    track_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("caption_tracks.id", ondelete="SET NULL")
    )
    media_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_assets.id", ondelete="SET NULL")
    )
    consent_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("consent_records.id", ondelete="SET NULL")
    )
    features: Mapped[list[str]] = mapped_column(ARRAY(Text))
    source_language: Mapped[str] = mapped_column(Text, server_default=text("'auto'"))
    target_languages: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    status: Mapped[str] = mapped_column(Text, server_default=text("'awaiting-consent'"))
    # Real progress reported by the worker (0-1); NULL when unknown.
    progress: Mapped[float | None] = mapped_column(REAL)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("3"))
    idempotency_key: Mapped[str | None] = mapped_column(Text)
    worker_task_id: Mapped[str | None] = mapped_column(Text)
    billed_seconds: Mapped[int | None] = mapped_column(Integer)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class AiJobResult(Base):
    __tablename__ = "ai_job_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "owner_id"],
            ["ai_jobs.id", "ai_jobs.owner_id"],
            ondelete="CASCADE",
            name="fk_ai_job_results_job",
        ),
        CheckConstraint(f"kind in {RESULT_KINDS}", name="kind"),
        CheckConstraint("jsonb_typeof(payload) in ('array','object')", name="payload"),
        CheckConstraint("item_count >= 0", name="count"),
        CheckConstraint("applied_at is null or discarded_at is null", name="decision"),
        Index("ix_ai_job_results_job", "job_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(Text)
    # Proposed cues in the API shape (seconds), plus per-cue confidence / needs_review.
    payload: Mapped[Any] = mapped_column(JSONB)
    item_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("(now() + interval '30 days')")
    )
    created_at: Mapped[datetime] = created_at()


class UsageRecord(Base):
    """Reserve -> settle/release. UNIQUE(job_id, feature) stops double charging on retries."""

    __tablename__ = "usage_records"
    __table_args__ = (
        UniqueConstraint("job_id", "feature", name="uq_usage_records_job_feature"),
        CheckConstraint(f"feature in {AI_FEATURES}", name="feature"),
        CheckConstraint("quantity_seconds >= 0", name="quantity"),
        CheckConstraint(f"status in {USAGE_STATUSES}", name="status"),
        CheckConstraint("status <> 'settled' or settled_at is not null", name="settled"),
        CheckConstraint("cost_micro_usd is null or cost_micro_usd >= 0", name="cost"),
        CheckConstraint("period_month = date_trunc('month', period_month)::date", name="period"),
        Index("ix_usage_records_owner_period", "owner_id", "period_month"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_jobs.id", ondelete="SET NULL"))
    feature: Mapped[str] = mapped_column(Text)
    quantity_seconds: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, server_default=text("'reserved'"))
    # Internal processing cost; never shown as a price.
    cost_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    period_month: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = created_at()
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

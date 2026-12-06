"""Uploaded audio (or, with separate consent, video) for AI processing. Default retention 7 days."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._types import created_at, updated_at, uuid_pk

MEDIA_KINDS = ("audio", "video")
MEDIA_STATUSES = ("pending_upload", "uploaded", "verified", "rejected", "deleted")


class MediaAsset(Base):
    __tablename__ = "media_assets"
    __table_args__ = (
        UniqueConstraint("storage_bucket", "storage_path", name="uq_media_assets_storage"),
        # Deleting the project keeps the row (project_id -> NULL) so the file can still be purged.
        ForeignKeyConstraint(
            ["project_id", "owner_id"],
            ["projects.id", "projects.owner_id"],
            ondelete="SET NULL (project_id)",
            name="fk_media_assets_project",
        ),
        CheckConstraint(f"kind in {MEDIA_KINDS}", name="kind"),
        CheckConstraint(f"status in {MEDIA_STATUSES}", name="status"),
        CheckConstraint("status <> 'deleted' or deleted_at is not null", name="deleted"),
        CheckConstraint("char_length(storage_path) between 1 and 1024", name="path"),
        CheckConstraint("original_filename is null or char_length(original_filename) <= 255", name="filename"),
        CheckConstraint("char_length(mime_type) between 3 and 127", name="mime"),
        CheckConstraint("size_bytes > 0", name="size"),
        CheckConstraint("duration_ms is null or duration_ms > 0", name="duration"),
        CheckConstraint("sha256 is null or sha256 ~ '^[0-9a-f]{64}$'", name="sha256"),
        Index("ix_media_assets_owner", "owner_id"),
        Index("ix_media_assets_project", "project_id"),
        Index("ix_media_assets_expiry", "expires_at", postgresql_where=text("deleted_at is null")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    consent_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("consent_records.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending_upload'"))
    storage_bucket: Mapped[str] = mapped_column(Text)
    storage_path: Mapped[str] = mapped_column(Text)
    original_filename: Mapped[str | None] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(Text)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("(now() + interval '7 days')")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

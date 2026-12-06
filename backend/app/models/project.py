"""Projects, caption tracks and cues.

Child rows repeat `owner_id` and point at their parent through a composite
(id, owner_id) foreign key, so a row can never claim a different owner than its
project. Cue times are integer milliseconds (API: seconds).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    REAL,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._types import created_at, updated_at, uuid_pk

CUE_KINDS = ("dialogue", "effect", "music")
TRACK_SOURCES = ("manual", "import", "ai", "translation")


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_projects_id_owner"),
        UniqueConstraint("owner_id", "local_id", name="uq_projects_owner_local_id"),
        CheckConstraint("char_length(btrim(title)) between 1 and 60", name="title"),
        CheckConstraint("char_length(language) between 1 and 16", name="language"),
        CheckConstraint("jsonb_typeof(media) = 'object' and media ->> 'kind' in ('demo','local','none')", name="media"),
        CheckConstraint("local_id is null or char_length(local_id) between 1 and 64", name="local_id"),
        CheckConstraint("revision >= 1", name="revision"),
        Index("ix_projects_owner_updated", "owner_id", sql_text("updated_at desc")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text, server_default=sql_text("'ko'"))
    # Local video metadata only ({"kind":"local","name","size"}); the file itself is never stored.
    media: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=sql_text("""'{"kind":"none"}'::jsonb"""))
    # The browser-side project id, kept so a retried cloud migration doesn't create duplicates.
    local_id: Mapped[str | None] = mapped_column(Text)
    # Optimistic-locking counter; every save must send the revision it started from.
    revision: Mapped[int] = mapped_column(Integer, server_default=sql_text("1"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class CaptionTrack(Base):
    __tablename__ = "caption_tracks"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_caption_tracks_id_owner"),
        ForeignKeyConstraint(
            ["project_id", "owner_id"],
            ["projects.id", "projects.owner_id"],
            ondelete="CASCADE",
            name="fk_caption_tracks_project",
        ),
        CheckConstraint("char_length(language) between 1 and 16", name="language"),
        CheckConstraint("char_length(btrim(label)) between 1 and 40", name="label"),
        CheckConstraint(f"source in {TRACK_SOURCES}", name="source"),
        CheckConstraint("revision >= 1", name="revision"),
        Index("uq_caption_tracks_primary", "project_id", unique=True, postgresql_where=sql_text("is_primary")),
        Index("ix_caption_tracks_project", "project_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    language: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    # The track the studio edits (StudioProject.cues). At most one per project.
    is_primary: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    source: Mapped[str] = mapped_column(Text, server_default=sql_text("'manual'"))
    revision: Mapped[int] = mapped_column(Integer, server_default=sql_text("1"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class CaptionCue(Base):
    __tablename__ = "caption_cues"
    __table_args__ = (
        UniqueConstraint("track_id", "client_id", name="uq_caption_cues_track_client"),
        ForeignKeyConstraint(
            ["track_id", "owner_id"],
            ["caption_tracks.id", "caption_tracks.owner_id"],
            ondelete="CASCADE",
            name="fk_caption_cues_track",
        ),
        CheckConstraint("char_length(client_id) between 1 and 64", name="client_id"),
        CheckConstraint("start_ms >= 0", name="start"),
        CheckConstraint("end_ms > start_ms", name="end_after_start"),
        CheckConstraint(f"kind in {CUE_KINDS}", name="kind"),
        CheckConstraint("speaker is null or char_length(speaker) between 1 and 20", name="speaker"),
        CheckConstraint("char_length(text) <= 2000", name="text"),
        CheckConstraint("confidence is null or (confidence >= 0 and confidence <= 1)", name="confidence"),
        Index("ix_caption_cues_track_start", "track_id", "start_ms"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    track_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    # Cue.id from the editor (e.g. "c1a2b3"), preserved across saves.
    client_id: Mapped[str] = mapped_column(Text)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    speaker: Mapped[str | None] = mapped_column(Text)
    # Raw text: no [brackets], ♪ marks or speaker labels (added only when rendering).
    text: Mapped[str] = mapped_column(Text, server_default=sql_text("''"))
    confidence: Mapped[float | None] = mapped_column(REAL)
    needs_review: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

"""Profiles, consent, preferences, saved styles/themes, subscriptions."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._types import created_at, updated_at, uuid_pk

CONSENT_TYPES = ("terms", "privacy", "ai_audio_upload", "ai_video_upload")
PLAN_IDS = ("free", "starter", "creator-pro", "team")
SUBSCRIPTION_STATUSES = ("active", "trialing", "past_due", "canceled", "incomplete")


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint("char_length(display_name) between 1 and 30", name="display_name"),
        CheckConstraint("char_length(locale) between 2 and 16", name="locale"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE", name="fk_profiles_user"), primary_key=True
    )
    display_name: Mapped[str] = mapped_column(Text)
    locale: Mapped[str] = mapped_column(Text, server_default=text("'ko'"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ConsentRecord(Base):
    """Append-only (an UPDATE trigger rejects edits)."""

    __tablename__ = "consent_records"
    __table_args__ = (
        CheckConstraint(f"consent_type in {CONSENT_TYPES}", name="type"),
        CheckConstraint("char_length(document_version) between 1 and 32", name="version"),
        CheckConstraint("jsonb_typeof(context) = 'object'", name="context"),
        CheckConstraint("user_agent is null or char_length(user_agent) <= 512", name="user_agent"),
        Index("ix_consent_records_user_type", "user_id", "consent_type", text("created_at desc")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"))
    consent_type: Mapped[str] = mapped_column(Text)
    document_version: Mapped[str] = mapped_column(Text)
    granted: Mapped[bool] = mapped_column(Boolean)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()


class CaptionStyleRecord(Base):
    __tablename__ = "caption_styles"
    __table_args__ = (
        UniqueConstraint("owner_id", "local_id", name="uq_caption_styles_owner_local_id"),
        CheckConstraint("char_length(btrim(name)) between 1 and 40", name="name"),
        CheckConstraint("jsonb_typeof(style) = 'object'", name="style"),
        CheckConstraint("local_id is null or char_length(local_id) between 1 and 64", name="local_id"),
        Index("ix_caption_styles_owner", "owner_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"))
    local_id: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    style: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class UiTheme(Base):
    __tablename__ = "ui_themes"
    __table_args__ = (
        UniqueConstraint("owner_id", "local_id", name="uq_ui_themes_owner_local_id"),
        CheckConstraint("char_length(btrim(name)) between 1 and 40", name="name"),
        CheckConstraint("jsonb_typeof(theme) = 'object'", name="theme"),
        CheckConstraint("local_id is null or char_length(local_id) between 1 and 64", name="local_id"),
        Index("ix_ui_themes_owner", "owner_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"))
    local_id: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    theme: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class UserPreference(Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(ui_settings) = 'object'", name="ui"),
        CheckConstraint("caption_style is null or jsonb_typeof(caption_style) = 'object'", name="caption"),
        CheckConstraint("active_theme_ref is null or char_length(active_theme_ref) <= 64", name="theme_ref"),
        CheckConstraint("revision >= 1", name="revision"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    ui_settings: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    caption_style: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    active_caption_style_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("caption_styles.id", ondelete="SET NULL")
    )
    active_theme_ref: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Subscription(Base):
    """No row (or no current row) means the Free plan."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("provider", "provider_subscription_id", name="uq_subscriptions_provider_ref"),
        CheckConstraint(f"plan_id in {PLAN_IDS}", name="plan"),
        CheckConstraint(f"status in {SUBSCRIPTION_STATUSES}", name="status"),
        CheckConstraint(
            "current_period_end is null or current_period_start is null or current_period_end > current_period_start",
            name="period",
        ),
        Index(
            "uq_subscriptions_one_current",
            "user_id",
            unique=True,
            postgresql_where=text("status in ('active','trialing','past_due')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"))
    plan_id: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(Text)
    provider_subscription_id: Mapped[str | None] = mapped_column(Text)
    current_period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

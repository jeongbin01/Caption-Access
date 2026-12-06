"""Self-hosted accounts: users, refresh-token sessions, one-time email tokens (migration 0003)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._types import created_at, updated_at, uuid_pk

TOKEN_PURPOSES = ("verify_email", "reset_password")
SESSION_REVOKE_REASONS = ("rotated", "logout", "reuse_detected", "password_changed", "account_deleted")


class User(Base):
    """Login identity. `password_hash` is null for accounts copied from the previous auth
    system by migration 0003 (hashes couldn't be carried over); they set one via password reset."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("char_length(email) between 3 and 254", name="email"),
        CheckConstraint("email = lower(btrim(email))", name="email_normalized"),
        Index("uq_users_email", "email", unique=True),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class AuthSession(Base):
    """One refresh token. Rotation revokes the row and inserts its successor in the same
    `family_id`; presenting a revoked token again revokes the whole family (reuse detection).
    Only a SHA-256 of the token is stored."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash"),
        CheckConstraint(f"revoked_reason is null or revoked_reason in {SESSION_REVOKE_REASONS}", name="reason"),
        CheckConstraint("(revoked_at is null) = (revoked_reason is null)", name="revoked"),
        CheckConstraint("user_agent is null or char_length(user_agent) <= 512", name="user_agent"),
        CheckConstraint("expires_at > created_at", name="expiry"),
        Index("uq_auth_sessions_token_hash", "token_hash", unique=True),
        Index("ix_auth_sessions_family", "family_id"),
        Index("ix_auth_sessions_user_active", "user_id", postgresql_where=text("revoked_at is null")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    token_hash: Mapped[str] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(Text)


class AuthToken(Base):
    """One-time email token (verification / password reset). Stored as SHA-256 only."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(f"purpose in {TOKEN_PURPOSES}", name="purpose"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash"),
        CheckConstraint("expires_at > created_at", name="expiry"),
        Index("uq_auth_tokens_token_hash", "token_hash", unique=True),
        Index("ix_auth_tokens_user_purpose", "user_id", "purpose", postgresql_where=text("used_at is null")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

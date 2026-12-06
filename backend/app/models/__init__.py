"""SQLAlchemy models. Every model is imported here so Alembic sees it.

The schema itself is created by hand-written migrations (alembic/versions); a test
compares these models with the migrated database so the two cannot drift apart.
"""

from app.db.base import Base
from app.models.account import CaptionStyleRecord, ConsentRecord, Profile, Subscription, UiTheme, UserPreference
from app.models.ai import AiJob, AiJobResult, UsageRecord
from app.models.auth import AuthSession, AuthToken, User
from app.models.media import MediaAsset
from app.models.project import CaptionCue, CaptionTrack, Project

__all__ = [
    "AiJob",
    "AiJobResult",
    "AuthSession",
    "AuthToken",
    "Base",
    "CaptionCue",
    "CaptionStyleRecord",
    "CaptionTrack",
    "ConsentRecord",
    "MediaAsset",
    "Profile",
    "Project",
    "Subscription",
    "UiTheme",
    "UsageRecord",
    "User",
    "UserPreference",
]

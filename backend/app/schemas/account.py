"""/api/v1/me request and response bodies."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ConsentType = Literal["terms", "privacy", "ai_audio_upload", "ai_video_upload"]
LOCALE_PATTERN = r"^[a-z]{2,3}(-[A-Z]{2})?$"


class ConsentStatus(BaseModel):
    granted: bool
    document_version: str
    recorded_at: datetime


class ConsentSummary(BaseModel):
    """Latest decision per consent type; null when never recorded."""

    terms: ConsentStatus | None = None
    privacy: ConsentStatus | None = None
    ai_audio_upload: ConsentStatus | None = None
    ai_video_upload: ConsentStatus | None = None


class MeResponse(BaseModel):
    id: uuid.UUID
    email: str | None
    email_verified: bool
    display_name: str
    locale: str
    created_at: datetime
    consents: ConsentSummary
    # Current terms/privacy versions the user has not agreed to (the UI asks again).
    pending_consents: list[Literal["terms", "privacy"]]


class MeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=30)
    locale: str | None = Field(default=None, pattern=LOCALE_PATTERN, max_length=16)

    @field_validator("display_name")
    @classmethod
    def _trim(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("이름을 입력해 주세요.")
        return value


class ConsentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent_type: ConsentType
    granted: bool
    document_version: str = Field(min_length=1, max_length=32)


class ConsentRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    consent_type: ConsentType
    document_version: str
    granted: bool
    created_at: datetime


class AccountDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Typed by the user to confirm; must match the signed-in account's email.
    confirm_email: str = Field(min_length=3, max_length=320)
    # Re-authentication before an irreversible action.
    password: str = Field(min_length=1, max_length=128)

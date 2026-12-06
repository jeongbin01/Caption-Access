"""/api/v1/auth request and response bodies. Tokens travel in HttpOnly cookies, never in bodies."""

import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

PASSWORD_MIN = 8
PASSWORD_MAX = 128


def normalize_email(value: str) -> str:
    return value.strip().lower()


def _check_password(value: str) -> str:
    # Same rules as the signup form (lib/auth/schema.ts).
    if not re.search(r"[A-Za-z]", value):
        raise ValueError("영문자를 하나 이상 넣어 주세요.")
    if not re.search(r"[0-9]", value):
        raise ValueError("숫자를 하나 이상 넣어 주세요.")
    return value


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmailBody(_Body):
    email: EmailStr = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def _norm(cls, value: str) -> str:
        return normalize_email(value)


class RegisterRequest(EmailBody):
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    display_name: str = Field(min_length=1, max_length=30)
    # Versions of the terms / privacy policy shown on the form (must be the current ones).
    terms_version: str = Field(min_length=1, max_length=32)
    privacy_version: str = Field(min_length=1, max_length=32)

    @field_validator("password")
    @classmethod
    def _strength(cls, value: str) -> str:
        return _check_password(value)

    @field_validator("display_name")
    @classmethod
    def _trim(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("이름을 입력해 주세요.")
        return value


class LoginRequest(EmailBody):
    # No strength rules here: only compared with the stored hash.
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class TokenRequest(_Body):
    token: str = Field(min_length=20, max_length=128)


class ResetPasswordRequest(TokenRequest):
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)

    @field_validator("password")
    @classmethod
    def _strength(cls, value: str) -> str:
        return _check_password(value)


class ChangePasswordRequest(_Body):
    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX)
    new_password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)

    @field_validator("new_password")
    @classmethod
    def _strength(cls, value: str) -> str:
        return _check_password(value)


class AcceptedResponse(BaseModel):
    """Same answer whether or not the email belongs to an account (no enumeration)."""

    status: Literal["accepted"] = "accepted"


class SessionUser(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    email_verified: bool


class SessionResponse(BaseModel):
    user: SessionUser
    # Send back as `X-CSRF-Token` on POST/PUT/PATCH/DELETE when authenticating with cookies.
    csrf_token: str
    access_expires_in: int

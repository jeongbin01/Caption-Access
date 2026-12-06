"""Passwords, access tokens and opaque one-time / refresh tokens.

- Passwords: Argon2id (argon2-cffi defaults, rehashed automatically when parameters change).
- Access token: short-lived JWT signed with JWT_SECRET_KEY (HMAC). Only the configured
  algorithm is accepted, and `iss`, `aud`, `typ`, `exp`, `iat`, `sub`, `sid` are required.
- Refresh / email tokens: 256-bit random strings; only their SHA-256 is stored.
"""

import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.core.errors import AppError

ISSUER = "caption-access"
AUDIENCE = "caption-access-api"


class AuthError(AppError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(401, code, message)


class AuthNotConfiguredError(AppError):
    def __init__(self) -> None:
        super().__init__(503, "auth_not_configured", "로그인 서비스가 아직 연결되지 않았어요.")


INVALID = "로그인 정보가 올바르지 않아요. 다시 로그인해 주세요."
EXPIRED = "로그인이 만료되었어요. 다시 로그인해 주세요."


@dataclass(frozen=True)
class AuthUser:
    """The caller, as proven by a verified access token. `session_id` is the refresh family."""

    id: uuid.UUID
    session_id: uuid.UUID


# --- passwords ---
_hasher = PasswordHasher()  # argon2id, t=3, m=64 MiB, p=4
# Verifying against this when the account doesn't exist keeps response times alike.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# --- opaque tokens ---
def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def same_token(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


# --- access tokens ---
def _secret(settings: Settings) -> str:
    if settings.jwt_secret_key is None:
        raise AuthNotConfiguredError()
    return settings.jwt_secret_key.get_secret_value()


def issue_access_token(settings: Settings, user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[str, int]:
    """Returns (token, lifetime in seconds)."""
    now = int(time.time())
    ttl = settings.access_token_expire_minutes * 60
    payload = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "typ": "access",
        "sub": str(user_id),
        "sid": str(session_id),
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(payload, _secret(settings), algorithm=settings.jwt_algorithm), ttl


def verify_access_token(settings: Settings, token: str) -> AuthUser:
    secret = _secret(settings)
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            audience=AUDIENCE,
            issuer=ISSUER,
            leeway=settings.jwt_leeway_seconds,
            options={"require": ["exp", "iat", "sub", "sid", "iss", "aud", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("token_expired", EXPIRED) from exc
    except jwt.PyJWTError as exc:
        raise AuthError("invalid_token", INVALID) from exc
    if claims.get("typ") != "access":
        raise AuthError("invalid_token", INVALID)
    try:
        return AuthUser(id=uuid.UUID(str(claims["sub"])), session_id=uuid.UUID(str(claims["sid"])))
    except ValueError as exc:
        raise AuthError("invalid_token", INVALID) from exc

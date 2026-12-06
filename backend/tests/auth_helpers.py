"""Signs access tokens the way the API does (HS256 with a test-only key)."""

import time
import uuid
from typing import Any

import jwt

from app.core.security import AUDIENCE, ISSUER

TEST_JWT_SECRET = "test-only-jwt-secret-that-is-long-enough-0123456789"


def claims(user_id: uuid.UUID | str | None = None, session_id: uuid.UUID | str | None = None, **overrides: Any) -> dict:
    now = int(time.time())
    base: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "typ": "access",
        "sub": str(user_id or uuid.uuid4()),
        "sid": str(session_id or uuid.uuid4()),
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + 900,
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


def sign(payload: dict[str, Any], secret: str = TEST_JWT_SECRET, algorithm: str = "HS256") -> str:
    return jwt.encode(payload, secret, algorithm=algorithm)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}

"""Passwords (Argon2id) and access-token verification."""

import base64
import json
import uuid

import jwt
import pytest

from app.core.config import Settings
from app.core.security import (
    AuthError,
    AuthNotConfiguredError,
    hash_password,
    issue_access_token,
    new_opaque_token,
    password_needs_rehash,
    token_digest,
    verify_access_token,
    verify_password,
)
from tests.auth_helpers import TEST_JWT_SECRET, claims, sign


def settings(**overrides: object) -> Settings:
    return Settings(jwt_secret_key=TEST_JWT_SECRET, **overrides)  # type: ignore[arg-type]


def test_password_hash_is_argon2id_and_verifies() -> None:
    h = hash_password("correct horse 1")
    assert h.startswith("$argon2id$")
    assert "correct horse" not in h
    assert verify_password(h, "correct horse 1")
    assert not verify_password(h, "wrong horse 1")
    assert not password_needs_rehash(h)


def test_password_hashes_are_salted() -> None:
    assert hash_password("same-pass-1") != hash_password("same-pass-1")


def test_missing_or_broken_hash_never_verifies() -> None:
    assert not verify_password(None, "anything1")
    assert not verify_password("not-a-hash", "anything1")


def test_opaque_tokens_are_random_and_stored_as_sha256() -> None:
    a, b = new_opaque_token(), new_opaque_token()
    assert a != b and len(a) >= 40
    assert len(token_digest(a)) == 64 and token_digest(a) != a


def test_issue_and_verify_roundtrip() -> None:
    s = settings()
    uid, sid = uuid.uuid4(), uuid.uuid4()
    token, ttl = issue_access_token(s, uid, sid)
    assert ttl == 15 * 60
    user = verify_access_token(s, token)
    assert (user.id, user.session_id) == (uid, sid)


def test_expired_token() -> None:
    with pytest.raises(AuthError) as info:
        verify_access_token(settings(), sign(claims(iat=1, exp=2)))
    assert info.value.code == "token_expired"


def test_leeway_allows_small_clock_skew() -> None:
    import time

    now = int(time.time())
    verify_access_token(settings(), sign(claims(iat=now - 100, exp=now - 10)))


@pytest.mark.parametrize(
    "override",
    [{"aud": "authenticated"}, {"iss": "https://x.supabase.co/auth/v1"}, {"typ": "refresh"}, {"sub": "not-a-uuid"}],
)
def test_rejects_wrong_claims(override: dict) -> None:
    with pytest.raises(AuthError) as info:
        verify_access_token(settings(), sign(claims(**override)))
    assert info.value.code == "invalid_token"


@pytest.mark.parametrize("missing", ["exp", "iat", "sub", "sid", "iss", "aud", "typ"])
def test_rejects_missing_required_claims(missing: str) -> None:
    with pytest.raises(AuthError):
        verify_access_token(settings(), sign(claims(**{missing: None})))


def test_rejects_wrong_secret_and_tampering() -> None:
    with pytest.raises(AuthError):
        verify_access_token(settings(), sign(claims(), secret="another-secret-that-is-long-enough-123456"))
    head, payload, sig = sign(claims()).split(".")
    data = json.loads(base64.urlsafe_b64decode(payload + "=="))
    data["sub"] = str(uuid.uuid4())
    forged = base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
    with pytest.raises(AuthError):
        verify_access_token(settings(), f"{head}.{forged}.{sig}")


def test_rejects_alg_none_and_other_algorithms() -> None:
    unsigned = jwt.encode(claims(), key=None, algorithm="none")  # type: ignore[arg-type]
    with pytest.raises(AuthError):
        verify_access_token(settings(), unsigned)
    with pytest.raises(AuthError):
        verify_access_token(settings(), sign(claims(), algorithm="HS512"))


def test_garbage_token() -> None:
    with pytest.raises(AuthError):
        verify_access_token(settings(), "garbage")


def test_requires_configuration() -> None:
    with pytest.raises(AuthNotConfiguredError):
        verify_access_token(Settings(), sign(claims()))


def test_jwt_secret_must_be_long() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(jwt_secret_key="short")  # type: ignore[arg-type]


def test_production_requires_secret_and_secure_cookies() -> None:
    from pydantic import ValidationError

    prod = {
        "app_env": "production",
        "cors_origins": ["https://caption-access.app"],
        "app_base_url": "https://caption-access.app",
        "smtp_host": "smtp.mail-provider.com",
        "smtp_user": "apikey",
        "smtp_password": "p" * 20,
        "smtp_from_email": "no-reply@caption-access.app",
    }
    with pytest.raises(ValidationError):
        Settings(**prod)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Settings(**prod, jwt_secret_key=TEST_JWT_SECRET, cookie_secure=False)  # type: ignore[arg-type]
    assert Settings(**prod, jwt_secret_key=TEST_JWT_SECRET).secure_cookies is True  # type: ignore[arg-type]

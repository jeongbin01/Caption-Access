"""Rate limiter and mail backends (no network)."""

from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.rate_limit import (
    DisabledRateLimiter,
    Limit,
    MemoryRateLimiter,
    RateLimitedError,
    RedisRateLimiter,
    _key,
)
from app.services.mailer import DisabledMailer, OutboxMailer, SmtpMailer, build_mailer


def test_memory_limiter_blocks_after_limit() -> None:
    limiter, limit = MemoryRateLimiter(), Limit("t", 2, 60)
    limiter.hit(limit, "a@example.com")
    limiter.hit(limit, "A@example.com ")  # same identifier after normalization
    with pytest.raises(RateLimitedError) as info:
        limiter.hit(limit, "a@example.com")
    assert info.value.status_code == 429
    assert info.value.headers and int(info.value.headers["Retry-After"]) >= 1
    limiter.hit(limit, "b@example.com")  # others unaffected


def test_rate_limit_keys_do_not_contain_raw_identifiers() -> None:
    key = _key(Limit("login:acct", 1, 60), "someone@example.com")
    assert "someone" not in key and "example" not in key


def test_redis_outage_fails_open() -> None:
    from redis import Redis

    limiter = RedisRateLimiter(Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2))
    limiter.hit(Limit("t", 0, 60), "x")  # no exception


def test_mailer_selection(tmp_path: Path) -> None:
    assert isinstance(build_mailer(Settings()), DisabledMailer)
    assert isinstance(build_mailer(Settings(mail_outbox_dir=str(tmp_path))), OutboxMailer)
    assert isinstance(build_mailer(Settings(smtp_host="smtp.example.com", mail_outbox_dir=str(tmp_path))), SmtpMailer)
    # An explicit provider wins over leftovers.
    assert isinstance(
        build_mailer(Settings(mail_provider="outbox", smtp_host="smtp.example.com", mail_outbox_dir=str(tmp_path))),
        OutboxMailer,
    )


def test_outbox_writes_eml(tmp_path: Path) -> None:
    OutboxMailer(str(tmp_path)).send("to@example.com", "제목", "본문 http://localhost:3000/x#token=abc")
    files = list(tmp_path.glob("*.eml"))
    assert len(files) == 1
    assert b"to@example.com" in files[0].read_bytes()


def test_disabled_limiter_never_blocks_and_is_refused_in_production() -> None:
    import pytest
    from pydantic import ValidationError

    from app.core.config import Settings

    limiter = DisabledRateLimiter()
    for _ in range(50):
        limiter.hit(Limit("t", 1, 60), "a@example.com")
    with pytest.raises(ValidationError):
        Settings(
            database_url="postgresql://u:p@localhost/db",  # type: ignore[arg-type]
            app_env="production",
            rate_limit_enabled=False,
            jwt_secret_key="x" * 40,  # type: ignore[arg-type]
            cors_origins="https://caption-access.app",  # type: ignore[arg-type]
            app_base_url="https://caption-access.app",
            smtp_host="smtp.mail-provider.com",
            smtp_user="apikey",
            smtp_password="p" * 20,  # type: ignore[arg-type]
            smtp_from_email="no-reply@caption-access.app",
        )

"""Fixed-window request limits in Redis (login, signup, email sending).

Keys hold a SHA-256 of the identifier (email / IP), never the raw value. If Redis is down
the limiter lets the request through and logs a warning, so a cache outage doesn't lock
everyone out; passwords are still protected by Argon2's cost.
"""

import hashlib
import logging
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger("app.security")


@dataclass(frozen=True)
class Limit:
    name: str
    max_requests: int
    window_seconds: int


LOGIN_PER_ACCOUNT = Limit("login:acct", 10, 15 * 60)
LOGIN_PER_IP = Limit("login:ip", 50, 15 * 60)
REGISTER_PER_IP = Limit("register:ip", 10, 60 * 60)
EMAIL_PER_ACCOUNT = Limit("email:acct", 3, 60 * 60)
# At most one account email per address per minute (resend button cooldown).
EMAIL_COOLDOWN = Limit("email:cooldown", 1, 60)
EMAIL_PER_IP = Limit("email:ip", 20, 60 * 60)
REFRESH_PER_IP = Limit("refresh:ip", 300, 5 * 60)
PASSWORD_PER_USER = Limit("password:user", 10, 15 * 60)


class RateLimitedError(AppError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            429,
            "rate_limited",
            "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.",
            details=[{"retry_after": max(1, retry_after)}],
            headers={"Retry-After": str(max(1, retry_after))},
        )


class RateLimiter(Protocol):
    def hit(self, limit: Limit, identifier: str) -> None: ...


def _key(limit: Limit, identifier: str) -> str:
    digest = hashlib.sha256(identifier.strip().lower().encode()).hexdigest()[:32]
    window = int(time.time()) // limit.window_seconds
    return f"ca:rl:{limit.name}:{digest}:{window}"


class RedisRateLimiter:
    def __init__(self, client: Redis) -> None:
        self._redis = client

    def hit(self, limit: Limit, identifier: str) -> None:
        key = _key(limit, identifier)
        try:
            pipe = self._redis.pipeline()
            pipe.incr(key)
            pipe.expire(key, limit.window_seconds, nx=True)
            count = int(pipe.execute()[0])
        except RedisError as exc:
            logger.warning("Rate limiter unavailable (%s); allowing request", type(exc).__name__)
            return
        if count > limit.max_requests:
            logger.warning("Rate limit exceeded: %s", limit.name)
            raise RateLimitedError(limit.window_seconds - int(time.time()) % limit.window_seconds)


class MemoryRateLimiter:
    """For tests and single-process tools."""

    def __init__(self, ignore: frozenset[str] = frozenset()) -> None:
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()
        self._ignore = ignore  # limit names tests opt out of (e.g. the 1-minute email cooldown)

    def hit(self, limit: Limit, identifier: str) -> None:
        if limit.name in self._ignore:
            return
        key = _key(limit, identifier)
        with self._lock:
            self._counts[key] = self._counts.get(key, 0) + 1
            count = self._counts[key]
        if count > limit.max_requests:
            raise RateLimitedError(limit.window_seconds)


class DisabledRateLimiter:
    """RATE_LIMIT_ENABLED=false (development only; refused in production by settings)."""

    def hit(self, limit: Limit, identifier: str) -> None:  # noqa: ARG002
        return None


@lru_cache
def get_rate_limiter() -> RateLimiter:
    settings = get_settings()
    if not settings.rate_limit_enabled:
        logger.warning("Rate limiting is disabled (RATE_LIMIT_ENABLED=false); development only")
        return DisabledRateLimiter()
    url = settings.redis_url.get_secret_value()
    return RedisRateLimiter(Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2))

"""Cross-process "only one at a time" guard for periodic jobs (Redis SET NX with a TTL).

The TTL bounds how long a crashed worker can block the next run. Release only deletes the
key if it still holds our token, so a run that outlived its TTL can't free someone else's lock.
"""

import logging
import secrets
from collections.abc import Iterator
from contextlib import contextmanager

from redis import Redis
from redis.exceptions import RedisError

logger = logging.getLogger("app.workers")

_RELEASE = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


@contextmanager
def single_run(client: Redis, name: str, ttl_seconds: int) -> Iterator[bool]:
    """Yields True if this process got the lock, False if another run holds it."""
    key = f"lock:{name}"
    token = secrets.token_hex(16)
    acquired = bool(client.set(key, token, nx=True, ex=ttl_seconds))
    try:
        yield acquired
    finally:
        if acquired:
            try:
                client.eval(_RELEASE, 1, key, token)
            except RedisError as exc:  # the TTL frees it anyway
                logger.warning("Could not release lock %s: %s", name, exc)

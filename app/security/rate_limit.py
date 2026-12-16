"""Rate limits kept in Redis, so every API process shares the same counters.

Fixed one-minute windows: the key for "login from 1.2.3.4" in the minute starting at
12:00 counts every attempt in that minute, and expires on its own afterwards. INCR is
atomic in Redis, so parallel requests can't undercount.
"""

import logging
import time
from dataclasses import dataclass
from functools import lru_cache

import redis

from app.config import get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after: int  # seconds until the window resets


@lru_cache
def get_redis() -> redis.Redis:
    # Short timeouts: a slow Redis must not make every request slow.
    return redis.Redis.from_url(
        get_settings().redis_url,
        decode_responses=True,
        socket_timeout=0.5,
        socket_connect_timeout=0.5,
    )


def hit(name: str, limit: int, window_seconds: int = 60, now: float | None = None) -> Decision:
    """Count one request against `name` and say whether it is within `limit`."""
    now = time.time() if now is None else now
    window = int(now // window_seconds)
    key = f"rate:{name}:{window}"
    retry_after = window_seconds - int(now % window_seconds)
    try:
        # One round trip: add 1, and make sure the key disappears after its window.
        pipe = get_redis().pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds + 1)
        count = int(pipe.execute()[0])
    except redis.RedisError:
        # Fail open: if Redis is down, let the request through and say so in the logs.
        # Passwords stay protected by the account lockout, which lives in PostgreSQL.
        log.warning("rate limit skipped: Redis unavailable", extra={"limit_name": name})
        return Decision(allowed=True, retry_after=0)
    return Decision(allowed=count <= limit, retry_after=retry_after)

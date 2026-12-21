"""Live notifications: Redis pub/sub for open pages, and the latest few for the bell.

Events are announced after the database commit, never before: an event about a payment
that was then rolled back would tell someone about money they never got. They are also
best-effort. The database is the record; if Redis is down, the money still moves and
only the live notice is lost, so a Redis error is logged and never raised.

Events carry data (an amount, a short name), not sentences: the web app writes the text,
so it can say it in the reader's language.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

import redis

from app.security.rate_limit import get_redis

logger = logging.getLogger(__name__)

KEEP = 20  # the bell shows the latest 20
KEEP_SECONDS = 7 * 24 * 3600


def channel(user_id: int) -> str:
    return f"events:{user_id}"


def _recent_key(user_id: int) -> str:
    return f"notifications:{user_id}"


def notify(user_id: int, kind: str, **data: Any) -> None:
    """Tell `user_id`'s open pages that something happened, and keep it for the bell."""
    payload = json.dumps({"kind": kind, "at": datetime.now(UTC).isoformat(), **data})
    try:
        pipe = get_redis().pipeline()
        pipe.lpush(_recent_key(user_id), payload)
        pipe.ltrim(_recent_key(user_id), 0, KEEP - 1)
        pipe.expire(_recent_key(user_id), KEEP_SECONDS)
        pipe.publish(channel(user_id), payload)
        pipe.execute()
    except redis.RedisError:
        logger.warning("event not delivered", extra={"kind": kind, "user_id": user_id})


def recent(user_id: int) -> list[dict[str, Any]]:
    """The latest events for the bell, newest first. Empty if Redis can't be reached."""
    try:
        items = get_redis().lrange(_recent_key(user_id), 0, KEEP - 1)
    except redis.RedisError:
        return []
    return [json.loads(item) for item in items]

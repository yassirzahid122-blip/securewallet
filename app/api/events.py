"""Live updates: a Server-Sent Events stream per user, and the latest events for the bell."""

import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app import metrics
from app.api.deps import Claims, CurrentUser
from app.config import get_settings
from app.services import events

router = APIRouter(tags=["events"])

KEEP_ALIVE_SECONDS = 15


@router.get("/notifications")
def notifications(user: CurrentUser) -> list[dict[str, Any]]:
    """Your latest notifications, newest first (kept 7 days)."""
    return events.recent(user.id)


@router.get(
    "/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def stream(request: Request, user: CurrentUser, claims: Claims) -> StreamingResponse:
    """Server-Sent Events: one `notification` event each time something happens to you.

    The stream ends when the access token it was opened with expires: a token is checked
    once, when the stream opens, so it must not keep a stream alive after its expiry. The
    client then opens a new one with a fresh token.
    """
    now = datetime.now(UTC)
    seconds = (claims.expires_at - now).total_seconds() if claims.expires_at else 0
    return StreamingResponse(
        _events(request, user.id, time.monotonic() + max(seconds, 0)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",  # tells proxies such as nginx not to hold it back
        },
    )


async def _events(request: Request, user_id: int, until: float) -> AsyncIterator[str]:
    # One Redis connection per open stream, subscribed only to this user's channel: a
    # user can only ever receive their own events.
    client = aioredis.from_url(get_settings().redis_url, decode_responses=True)
    pubsub = client.pubsub()
    metrics.LIVE_STREAMS.inc()
    try:
        await pubsub.subscribe(events.channel(user_id))
        yield "retry: 3000\n\n"  # if the line drops, the browser tries again in 3 seconds
        while time.monotonic() < until and not await request.is_disconnected():
            wait = min(KEEP_ALIVE_SECONDS, until - time.monotonic())
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=wait)
            if message is not None:
                yield f"event: notification\ndata: {message['data']}\n\n"
            else:
                # A comment line now and then keeps proxies from closing a quiet stream.
                yield ": keep-alive\n\n"
    except aioredis.RedisError:
        pass  # Redis went away: end the stream, and the client reconnects
    finally:
        metrics.LIVE_STREAMS.dec()
        await pubsub.aclose()
        await client.aclose()

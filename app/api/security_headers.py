"""Security headers on every response.

An API mostly returns JSON, so these are cheap insurance rather than the main defence:
they tell browsers not to guess content types, not to frame the API, not to send it the
page's address, and not to cache balances or tokens.
"""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.responses import Response

from app.config import get_settings

# Swagger UI and ReDoc load scripts from a CDN, which "default-src 'none'" would block,
# so these pages only get a frame-ancestors rule.
_DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc"})


async def _security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("Referrer-Policy", "no-referrer")
    # Responses carry balances, histories and tokens: no browser or proxy cache may keep them.
    headers.setdefault("Cache-Control", "no-store")
    if request.url.path in _DOCS_PATHS:
        # The docs page may be framed only by the sites listed in settings (none by default).
        ancestors = get_settings().docs_frame_ancestors
        headers.setdefault("Content-Security-Policy", f"frame-ancestors {ancestors}")
        if ancestors == "'none'":
            headers.setdefault("X-Frame-Options", "DENY")
    else:
        # JSON needs no scripts, styles or frames: allow nothing at all.
        headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        headers.setdefault("X-Frame-Options", "DENY")
    if get_settings().app_env == "production":
        # HTTPS only, for a year, once a browser has seen the site over HTTPS. Not in
        # development, where the API runs on plain http://localhost.
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


def install(app: FastAPI) -> None:
    app.middleware("http")(_security_headers)

"""The refresh token in an HttpOnly cookie, for the web app.

Why: a token kept in the page's memory is lost on reload, and one kept in localStorage
can be read by any script injected into the page. An HttpOnly cookie survives a reload
and no script can read it; the browser just sends it back to /auth.

Cookie mode is opt-in with the `X-Session-Cookie: true` header, and the two modes never
mix: in cookie mode the token is only ever in the cookie, never in a response body, and
/auth/refresh reads the cookie only in cookie mode. So a script that calls /auth/refresh
itself still can't get hold of the token to use somewhere else.

Cross-site requests: SameSite=Strict stops other sites from sending the cookie at all,
and the custom header can't be added to a cross-site request without a CORS preflight,
which this API never allows.
"""

from typing import Annotated

from fastapi import Header, Request, Response

from app.config import get_settings

COOKIE_PATH = "/auth"  # sent only to the auth routes, not with every API call

SessionCookieMode = Annotated[
    bool,
    Header(
        alias="X-Session-Cookie",
        description="true: keep the refresh token in an HttpOnly cookie, not the body",
    ),
]


def set_refresh_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.refresh_cookie_name,
        token,
        max_age=settings.refresh_token_days * 24 * 3600,
        path=COOKIE_PATH,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        settings.refresh_cookie_name,
        path=COOKIE_PATH,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(get_settings().refresh_cookie_name)

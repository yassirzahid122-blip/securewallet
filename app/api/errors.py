"""One JSON shape for every error the API returns.

    {"error": {"code": "insufficient_funds", "message": "Insufficient funds",
               "request_id": "3f2a..."}}

`code` is stable and meant for programs (a client branches on it); `message` is for
people and may change. Validation errors add `details`: which field, and what is wrong.
"""

import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import metrics
from app.logs import new_request_id, request_id_var
from app.security.audit import Client, client_var
from app.security.client_ip import client_ip

access_log = logging.getLogger("securewallet.access")
error_log = logging.getLogger("securewallet.errors")

# Codes for errors raised by FastAPI itself (missing token, unknown route...).
_CODES_BY_STATUS = {
    400: "bad_request",
    401: "not_authenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
}


class ApiError(Exception):
    """An error with a status, a stable code and a message, raised by the API layer."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": request_id_var.get(),
    }
    if details:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status_code, headers=headers)


def _expect[E: Exception](exc: Exception, kind: type[E]) -> E:
    """Narrow the handler's argument to the type it was registered for.

    Not an `assert`: Python drops asserts when run with -O, and Bandit flags them for that.
    """
    if not isinstance(exc, kind):
        raise TypeError(f"expected {kind.__name__}, got {type(exc).__name__}")
    return exc


async def _api_error(_: Request, error: Exception) -> Response:
    exc = _expect(error, ApiError)
    return error_response(exc.status_code, exc.code, exc.message, headers=exc.headers)


async def _http_error(_: Request, error: Exception) -> Response:
    exc = _expect(error, StarletteHTTPException)
    code = _CODES_BY_STATUS.get(exc.status_code, "http_error")
    return error_response(exc.status_code, code, str(exc.detail), headers=exc.headers)


async def _validation_error(_: Request, error: Exception) -> Response:
    exc = _expect(error, RequestValidationError)
    # Say which field is wrong and why, but never echo the submitted value back:
    # FastAPI's default does, which would send a rejected password back in the response.
    details = [
        {"field": ".".join(str(part) for part in err["loc"]), "message": err["msg"]}
        for err in exc.errors()
    ]
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error", "Request is invalid", details
    )


async def _request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give the request an ID, log one access line, and turn crashes into clean 500s."""
    request_id = new_request_id(request.headers.get("X-Request-ID"))
    token = request_id_var.set(request_id)
    client_token = client_var.set(
        Client(
            ip=client_ip(request),
            user_agent=request.headers.get("User-Agent"),
        )
    )
    started = time.perf_counter()
    try:
        try:
            response = await call_next(request)
        except Exception:
            # The full traceback goes to the log, tied to the request ID. The client gets
            # no internals, only the ID to quote when reporting the problem.
            error_log.exception("unhandled error")
            response = error_response(
                status.HTTP_500_INTERNAL_SERVER_ERROR, "internal_error", "Internal server error"
            )
        response.headers["X-Request-ID"] = request_id
        elapsed = time.perf_counter() - started
        # The router saved the matched route in the scope: label by its template.
        route = request.scope.get("route")
        template = getattr(route, "path", "unmatched")
        metrics.REQUESTS.labels(request.method, template, response.status_code).inc()
        metrics.LATENCY.labels(request.method, template).observe(elapsed)
        access_log.info(
            "%s %s %s",
            request.method,
            request.url.path,
            response.status_code,
            extra={
                "method": request.method,
                # Path only: query strings can carry tokens, so they are never logged.
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round(elapsed * 1000, 1),
            },
        )
        return response
    finally:
        request_id_var.reset(token)
        client_var.reset(client_token)


def install(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.middleware("http")(_request_context)

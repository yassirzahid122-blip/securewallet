"""Rate-limit dependencies for the routes that attackers and scripts aim at."""

from fastapi import Request, status

from app.api.deps import CurrentUser
from app.api.errors import ApiError
from app.config import get_settings
from app.security.rate_limit import hit


def client_ip(request: Request) -> str:
    # The address of whoever opened the connection. Behind a load balancer this would be
    # the balancer, so production runs Uvicorn with --proxy-headers and a trusted
    # --forwarded-allow-ips, never by reading X-Forwarded-For from any client.
    return request.client.host if request.client else "unknown"


def _enforce(name: str, limit: int) -> None:
    decision = hit(name, limit)
    if not decision.allowed:
        raise ApiError(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "rate_limited",
            "Too many requests, try again later",
            headers={"Retry-After": str(decision.retry_after)},
        )


def limit_login(request: Request) -> None:
    """Per IP address. Runs before the password is checked, so a flood of attempts can't
    keep the server busy computing Argon2 hashes either."""
    _enforce(f"login:{client_ip(request)}", get_settings().login_attempts_per_minute)


def limit_registration(request: Request) -> None:
    """Per IP address: each sign-up costs an Argon2 hash, and bots creating accounts in
    bulk are the first step of most abuse (OWASP API4 and API6)."""
    _enforce(f"register:{client_ip(request)}", get_settings().registrations_per_minute)


def limit_two_factor_login(request: Request) -> None:
    _enforce(f"login-2fa:{client_ip(request)}", get_settings().login_attempts_per_minute)


def limit_transfers(user: CurrentUser) -> None:
    """Per user: a stolen token can't drain a wallet with a burst of small transfers."""
    _enforce(f"transfers:{user.id}", get_settings().transfers_per_minute)

"""Rate-limit dependencies for the routes that attackers and scripts aim at."""

from fastapi import Request, status

from app.api.deps import CurrentUser
from app.api.errors import ApiError
from app.config import get_settings
from app.security.client_ip import client_ip as real_client_ip
from app.security.rate_limit import hit


def client_ip(request: Request) -> str:
    # See app/security/client_ip.py for how proxies are handled safely.
    return real_client_ip(request) or "unknown"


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


def limit_recipient_lookups(user: CurrentUser) -> None:
    """Per user: the name check must not become a way to list every user's name."""
    _enforce(f"recipient-lookup:{user.id}", get_settings().recipient_lookups_per_minute)


def limit_check_deposits(user: CurrentUser) -> None:
    """Per user: decoding photos costs CPU, so uploads can't come in a flood."""
    _enforce(f"check-deposit:{user.id}", get_settings().check_deposits_per_minute)


def limit_messages(user: CurrentUser) -> None:
    """Per user: a script can't flood the bank's inbox."""
    _enforce(f"message:{user.id}", get_settings().messages_per_minute)

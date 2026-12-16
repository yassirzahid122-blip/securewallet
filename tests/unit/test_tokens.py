from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from app.security.tokens import (
    ALGORITHM,
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_refresh_token,
    new_refresh_token,
)


def _secret() -> str:
    return get_settings().jwt_secret.get_secret_value()


def test_access_token_round_trip() -> None:
    assert decode_access_token(create_access_token(42)) == 42


def test_access_token_expires_after_15_minutes() -> None:
    issued = datetime.now(UTC) - timedelta(minutes=16)

    with pytest.raises(InvalidTokenError):
        decode_access_token(create_access_token(42, now=issued))


def test_token_signed_with_another_key_is_rejected() -> None:
    now = datetime.now(UTC)
    forged = jwt.encode(
        {"sub": "42", "type": "access", "iat": now, "exp": now + timedelta(minutes=5)},
        "an-attacker-secret-that-is-also-long-enough",
        algorithm=ALGORITHM,
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(forged)


def test_unsigned_alg_none_token_is_rejected() -> None:
    now = datetime.now(UTC)
    unsigned = jwt.encode(
        {"sub": "42", "type": "access", "iat": now, "exp": now + timedelta(minutes=5)},
        key=None,
        algorithm="none",
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(unsigned)


def test_token_of_another_type_is_rejected() -> None:
    now = datetime.now(UTC)
    other = jwt.encode(
        {"sub": "42", "type": "refresh", "iat": now, "exp": now + timedelta(minutes=5)},
        _secret(),
        algorithm=ALGORITHM,
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(other)


def test_tampered_token_is_rejected() -> None:
    token = create_access_token(42)
    tampered = token[:-2] + ("AA" if not token.endswith("AA") else "BB")

    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered)


def test_refresh_tokens_are_random_and_hashed() -> None:
    first, second = new_refresh_token(), new_refresh_token()

    assert first != second
    assert len(hash_refresh_token(first)) == 64
    assert hash_refresh_token(first) == hash_refresh_token(first)
    assert first not in hash_refresh_token(first)

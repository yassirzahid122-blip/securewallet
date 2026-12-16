from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from app.security.tokens import (
    ALGORITHM,
    PASSWORD_AND_OTP,
    InvalidTokenError,
    create_access_token,
    create_mfa_token,
    decode_access_token,
    decode_mfa_token,
    hash_refresh_token,
    new_refresh_token,
)


def _secret() -> str:
    return get_settings().jwt_secret.get_secret_value()


def test_access_token_round_trip() -> None:
    claims = decode_access_token(create_access_token(42))

    assert claims.user_id == 42
    assert claims.amr == ("pwd",)
    assert not claims.used_two_factor


def test_access_token_records_a_two_factor_login() -> None:
    assert decode_access_token(create_access_token(42, PASSWORD_AND_OTP)).used_two_factor


def test_mfa_and_access_tokens_cannot_stand_in_for_each_other() -> None:
    assert decode_mfa_token(create_mfa_token(7)) == 7
    with pytest.raises(InvalidTokenError):
        decode_access_token(create_mfa_token(7))  # a password alone gives no access
    with pytest.raises(InvalidTokenError):
        decode_mfa_token(create_access_token(7))


def test_mfa_token_expires_after_5_minutes() -> None:
    with pytest.raises(InvalidTokenError):
        decode_mfa_token(create_mfa_token(7, now=datetime.now(UTC) - timedelta(minutes=6)))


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

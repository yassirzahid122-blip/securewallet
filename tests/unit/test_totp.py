import pyotp
import pytest

from app.security import totp

NOW = 1_800_000_000.0  # a fixed moment, so the tests never depend on the real clock


@pytest.fixture
def secret() -> str:
    return totp.new_secret()


def test_current_code_matches_its_time_step(secret: str) -> None:
    code = pyotp.TOTP(secret).at(NOW)

    assert totp.matching_step(secret, code, now=NOW) == pyotp.TOTP(secret).timecode(NOW)


@pytest.mark.parametrize("seconds", [-30, 30])
def test_codes_from_the_next_window_either_side_are_accepted(secret: str, seconds: int) -> None:
    # A phone clock a few seconds off, or a code typed just as it changes, still works.
    assert totp.matching_step(secret, pyotp.TOTP(secret).at(NOW + seconds), now=NOW) is not None


@pytest.mark.parametrize("seconds", [-90, -60, 60, 90])
def test_older_or_later_codes_are_refused(secret: str, seconds: int) -> None:
    code = pyotp.TOTP(secret).at(NOW + seconds)
    current = {pyotp.TOTP(secret).at(NOW + s) for s in (-30, 0, 30)}
    if code in current:  # one chance in ~300,000 that two windows share a code
        pytest.skip("random collision")

    assert totp.matching_step(secret, code, now=NOW) is None


@pytest.mark.parametrize("code", ["", "12345", "1234567", "12345a", " 123456", "１２３４５６"])
def test_malformed_codes_are_refused(secret: str, code: str) -> None:
    assert totp.matching_step(secret, code, now=NOW) is None


def test_secret_is_stored_encrypted_and_decrypts_back(secret: str) -> None:
    stored = totp.encrypt_secret(secret)

    assert secret not in stored
    assert totp.encrypt_secret(secret) != stored  # random IV: same secret, new ciphertext
    assert totp.decrypt_secret(stored) == secret


def test_tampered_secret_is_refused(secret: str) -> None:
    stored = totp.encrypt_secret(secret)
    tampered = stored[:-4] + ("AAAA" if not stored.endswith("AAAA") else "BBBB")

    with pytest.raises(totp.InvalidSecretError):
        totp.decrypt_secret(tampered)


def test_setup_link_and_qr_code(secret: str) -> None:
    uri = totp.provisioning_uri(secret, "ali@example.com")

    assert uri.startswith("otpauth://totp/Atlas%20Savings%20%26%20Trust:ali%40example.com?")
    assert f"secret={secret}" in uri
    assert totp.qr_code_svg(uri).startswith("<svg")

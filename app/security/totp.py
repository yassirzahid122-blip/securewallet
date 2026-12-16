"""Time-based one-time passwords (TOTP, RFC 6238), as used by Google Authenticator.

The server and the phone share a random secret. Each 30-second window is numbered
(the "time step"), and the code for a window is an HMAC of that number with the secret,
cut down to 6 digits. Both sides compute it on their own, so nothing travels at login
except the code, and a code is useless after its window.
"""

import hmac
import time

import pyotp
import qrcode
import qrcode.image.svg
from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

# Accept the previous and next window too, so a phone clock a little off, or a code
# typed just as it changes, still works. Wider windows would give guessers more chances.
DRIFT_STEPS = 1


class InvalidSecretError(Exception):
    """The stored secret could not be decrypted (wrong key or tampered data)."""


def current_time() -> float:
    """The clock used to check codes. Tests replace it to move time forward."""
    return time.time()


def new_secret() -> str:
    return pyotp.random_base32()  # 160 random bits, as RFC 4226 recommends


def _fernet() -> Fernet:
    return Fernet(get_settings().totp_encryption_key.get_secret_value())


def encrypt_secret(secret: str) -> str:
    # Fernet = AES encryption + an HMAC, so the stored value can't be read or altered.
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(stored: str) -> str:
    try:
        return _fernet().decrypt(stored.encode()).decode()
    except InvalidToken:
        raise InvalidSecretError from None


def provisioning_uri(secret: str, email: str) -> str:
    """The otpauth:// link that authenticator apps read from the QR code."""
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=get_settings().totp_issuer)


def qr_code_svg(uri: str) -> str:
    # SVG text, so no image library is needed and the client can show it directly.
    image = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
    return image.to_string(encoding="unicode")


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """Return the time step a code belongs to, or None if it matches no allowed window.

    Returning the step (not just True) lets the caller refuse a code that was already
    used: a code seen by someone looking over the user's shoulder must not work twice.
    """
    # isascii() too: Python's isdigit() also accepts digits like "１" from other scripts.
    if not (len(code) == 6 and code.isascii() and code.isdigit()):
        return None
    totp = pyotp.TOTP(secret)
    current = totp.timecode(current_time() if now is None else now)
    for step in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
        # compare_digest takes the same time whether the first digit or the last differs,
        # so response times reveal nothing about the right code.
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None

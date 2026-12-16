"""Password hashing with Argon2 (through pwdlib).

Argon2 is slow and memory-hungry on purpose: checking one guess takes a fraction of a
second, which is fine for a login but makes guessing millions of passwords from a leaked
database very expensive. Each hash includes its own random salt.
"""

from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

_hasher = PasswordHash((Argon2Hasher(),))

# Used when someone logs in with an unknown email: we still check a hash, so the answer
# takes as long as for a real account and timing does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password-only-for-equal-timing")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _hasher.verify(password, password_hash)


def verify_against_dummy(password: str) -> None:
    _hasher.verify(password, _DUMMY_HASH)

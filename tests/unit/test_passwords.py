from app.security.passwords import hash_password, verify_password


def test_hash_is_argon2_and_not_the_password() -> None:
    hashed = hash_password("correct horse battery")

    assert hashed.startswith("$argon2id$")
    assert "correct horse battery" not in hashed


def test_same_password_gets_a_different_hash_each_time() -> None:
    # A random salt per hash: two users with the same password have different hashes.
    assert hash_password("same password 123") != hash_password("same password 123")


def test_verify_accepts_right_and_rejects_wrong_password() -> None:
    hashed = hash_password("correct horse battery")

    assert verify_password("correct horse battery", hashed)
    assert not verify_password("wrong horse battery", hashed)

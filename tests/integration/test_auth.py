import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import db
from app.models import RefreshToken, User
from tests.integration.conftest import PASSWORD

EMAIL = "ali@example.com"


def _register(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> httpx.Response:
    return client.post("/auth/register", json={"email": email, "password": password})


def _without_request_id(response: httpx.Response) -> dict[str, str]:
    error = dict(response.json()["error"])
    error.pop("request_id")
    return error


def _login(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> httpx.Response:
    return client.post("/auth/login", data={"username": email, "password": password})


def test_register_returns_the_user_without_the_password(client: TestClient) -> None:
    response = _register(client)

    assert response.status_code == 201
    assert set(response.json()) == {
        "id",
        "email",
        "full_name",
        "two_factor_enabled",
        "is_admin",
        "role",
    }
    assert (response.json()["is_admin"], response.json()["role"]) == (False, "user")
    assert response.json()["email"] == "ali@example.com"


def test_password_is_stored_only_as_an_argon2_hash(client: TestClient) -> None:
    _register(client)

    with db.get_sessionmaker()() as session:
        user = session.scalars(select(User)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


def test_email_is_case_insensitive_and_unique(client: TestClient) -> None:
    _register(client, "Ali@Example.com")

    assert _register(client, "ali@example.COM").status_code == 409
    assert _login(client, "ALI@example.com").status_code == 200


def test_short_password_and_bad_email_are_rejected(client: TestClient) -> None:
    assert _register(client, password="short").status_code == 422
    assert _register(client, email="not-an-email").status_code == 422


def test_login_returns_access_and_refresh_tokens(client: TestClient) -> None:
    _register(client)

    body = _login(client).json()

    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    assert body["access_token"] and body["refresh_token"]


def test_refresh_token_is_stored_hashed(client: TestClient) -> None:
    _register(client)
    refresh_token = _login(client).json()["refresh_token"]

    with db.get_sessionmaker()() as session:
        stored = session.scalars(select(RefreshToken)).one()
    assert stored.token_hash != refresh_token
    assert len(stored.token_hash) == 64


def test_wrong_password_and_unknown_email_get_the_same_answer(client: TestClient) -> None:
    _register(client)

    wrong_password = _login(client, password="not-the-right-password")
    unknown_email = _login(client, email="nobody@example.com")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"
    # Identical apart from the request id: nothing tells which case it was.
    assert _without_request_id(wrong_password) == _without_request_id(unknown_email)


def test_me_needs_a_valid_access_token(client: TestClient) -> None:
    _register(client)
    token = _login(client).json()["access_token"]

    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "ali@example.com"


def test_refresh_gives_a_new_working_access_token(client: TestClient) -> None:
    _register(client)
    refresh_token = _login(client).json()["refresh_token"]

    response = client.post("/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 200
    new_token = response.json()["access_token"]
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200
    )


def test_unknown_refresh_token_is_rejected(client: TestClient) -> None:
    response = client.post("/auth/refresh", json={"refresh_token": "made-up-token"})

    assert response.status_code == 401

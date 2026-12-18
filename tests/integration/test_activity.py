"""GET /auth/activity: your own sign-ins and security changes, and nobody else's."""

from fastapi.testclient import TestClient

from tests.integration.conftest import PASSWORD

Headers = dict[str, str]


def _login(client: TestClient, email: str, password: str = PASSWORD) -> int:
    response = client.post(
        "/auth/login",
        data={"username": email, "password": password},
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/131.0"},
    )
    return response.status_code


def _headers(client: TestClient, email: str) -> Headers:
    response = client.post("/auth/login", data={"username": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_shows_sign_ins_and_failed_tries_newest_first(client: TestClient) -> None:
    client.post("/auth/register", json={"email": "ali@example.com", "password": PASSWORD})
    assert _login(client, "ali@example.com", "a-wrong-password-123") == 401
    assert _login(client, "ali@example.com") == 200
    ali = _headers(client, "ali@example.com")

    events = client.get("/auth/activity", headers=ali).json()

    assert [e["action"] for e in events] == ["login.succeeded", "login.succeeded", "login.failed"]
    assert "Chrome" in events[1]["user_agent"]
    assert set(events[0]) == {"action", "created_at", "ip", "user_agent"}


def test_leaves_out_events_that_are_not_about_security(client: TestClient) -> None:
    client.post("/auth/register", json={"email": "ali@example.com", "password": PASSWORD})
    ali = _headers(client, "ali@example.com")
    client.post("/wallets", json={"currency": "MAD"}, headers=ali)

    actions = [e["action"] for e in client.get("/auth/activity", headers=ali).json()]

    assert actions == ["login.succeeded"]  # no user.registered, no wallet.created


def test_never_shows_another_users_events(client: TestClient) -> None:
    for email in ["ali@example.com", "sara@example.com"]:
        client.post("/auth/register", json={"email": email, "password": PASSWORD})
    _login(client, "sara@example.com", "a-wrong-password-123")
    ali = _headers(client, "ali@example.com")

    events = client.get("/auth/activity", headers=ali).json()

    assert [e["action"] for e in events] == ["login.succeeded"]


def test_needs_a_login(client: TestClient) -> None:
    assert client.get("/auth/activity").status_code == 401

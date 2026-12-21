"""The web app's refresh token lives in an HttpOnly cookie, never in a body it can read."""

from collections.abc import Callable

from fastapi.testclient import TestClient

from app.main import app

COOKIE = {"X-Session-Cookie": "true"}
PASSWORD = "a-long-test-password"


def _browser() -> TestClient:
    # https, so the client keeps and sends a Secure cookie, as a browser would.
    return TestClient(app, base_url="https://testserver")


def _log_in(browser: TestClient, email: str) -> dict[str, object]:
    form = {"username": email, "password": PASSWORD}
    response = browser.post("/auth/login", data=form, headers=COOKIE)
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_cookie_mode_sets_an_httponly_strict_cookie_and_no_token_in_the_body(
    make_user: Callable[[str], dict[str, str]],
) -> None:
    make_user("ali@example.com")
    browser = _browser()
    form = {"username": "ali@example.com", "password": PASSWORD}

    response = browser.post("/auth/login", data=form, headers=COOKIE)

    assert response.json()["refresh_token"] is None
    cookie = response.headers["set-cookie"]
    for part in ("sw_refresh=", "HttpOnly", "Secure", "SameSite=strict", "Path=/auth"):
        assert part in cookie


def test_a_reload_gets_a_new_session_from_the_cookie_alone(
    make_user: Callable[[str], dict[str, str]],
) -> None:
    make_user("ali@example.com")
    browser = _browser()
    _log_in(browser, "ali@example.com")
    first = browser.cookies.get("sw_refresh")

    # A reload: the page has no tokens, only the cookie the browser kept.
    refreshed = browser.post("/auth/refresh", headers=COOKIE)

    assert refreshed.status_code == 200
    assert refreshed.json()["refresh_token"] is None
    assert browser.cookies.get("sw_refresh") not in (None, first)  # rotated
    me = browser.get(
        "/auth/me", headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    )
    assert me.json()["email"] == "ali@example.com"


def test_the_cookie_is_ignored_without_the_header(
    make_user: Callable[[str], dict[str, str]],
) -> None:
    make_user("ali@example.com")
    browser = _browser()
    _log_in(browser, "ali@example.com")

    # Without the header, refresh wants a token in the body, so the cookie can never be
    # turned into a token a script could read.
    response = browser.post("/auth/refresh")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_refresh_token"


def test_reusing_an_old_cookie_ends_every_session(
    make_user: Callable[[str], dict[str, str]],
) -> None:
    make_user("ali@example.com")
    browser = _browser()
    _log_in(browser, "ali@example.com")
    stolen = browser.cookies.get("sw_refresh")
    browser.post("/auth/refresh", headers=COOKIE)  # the real user refreshes first

    replay = _browser().post("/auth/refresh", headers={**COOKIE, "Cookie": f"sw_refresh={stolen}"})
    after = browser.post("/auth/refresh", headers=COOKIE)

    assert replay.status_code == 401
    assert after.status_code == 401  # the reuse ended the real session too


def test_logout_clears_the_cookie_and_ends_its_session(
    make_user: Callable[[str], dict[str, str]],
) -> None:
    make_user("ali@example.com")
    browser = _browser()
    tokens = _log_in(browser, "ali@example.com")
    token = browser.cookies.get("sw_refresh")

    response = browser.post(
        "/auth/logout", headers={**COOKIE, "Authorization": f"Bearer {tokens['access_token']}"}
    )
    again = _browser().post("/auth/refresh", headers={**COOKIE, "Cookie": f"sw_refresh={token}"})

    assert response.status_code == 204
    assert (
        'sw_refresh=""' in response.headers["set-cookie"]
        or "Max-Age=0" in response.headers["set-cookie"]
    )
    assert again.status_code == 401


def test_api_clients_keep_tokens_in_the_body(
    client: TestClient, make_user: Callable[[str], dict[str, str]]
) -> None:
    make_user("ali@example.com")
    response = client.post(
        "/auth/login", data={"username": "ali@example.com", "password": PASSWORD}
    )

    assert response.json()["refresh_token"]
    assert "set-cookie" not in response.headers

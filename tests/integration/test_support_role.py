"""The support role: reads and answers customers' messages, and nothing else of the bank's."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.cli import main as cli
from tests.integration.conftest import Clock, password_login, two_factor_login

Headers = dict[str, str]
SUPPORT = "support@example.com"

# Everything a support agent must not do: money, checks, fraud, freezing, the audit log.
ADMIN_ONLY = [
    ("GET", "/admin/checks"),
    ("GET", "/admin/checks/1/front"),
    ("POST", "/admin/checks/1/approve"),
    ("POST", "/admin/checks/1/reject"),
    ("GET", "/admin/alerts"),
    ("POST", "/admin/alerts/1/review"),
    ("POST", "/admin/wallets/1/freeze"),
    ("POST", "/admin/wallets/1/unfreeze"),
    ("PUT", "/admin/wallets/1/daily-limit"),
    ("GET", "/admin/audit"),
]


@pytest.fixture
def support(client: TestClient, make_user: Callable[[str], Headers], clock: Clock) -> Headers:
    make_user(SUPPORT)
    assert cli(["make-support", SUPPORT]) == 0
    return two_factor_login(client, SUPPORT, clock)


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY)
def test_support_gets_403_on_check_fraud_and_account_routes(
    client: TestClient, support: Headers, method: str, path: str
) -> None:
    response = client.request(method, path, headers=support, json={})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_support_reads_and_answers_customers(
    client: TestClient, make_user: Callable[[str], Headers], support: Headers
) -> None:
    ali = make_user("ali@example.com")
    client.post("/messages", json={"body": "My card was declined"}, headers=ali)
    ali_id = client.get("/auth/me", headers=ali).json()["id"]

    inbox = client.get("/admin/messages", headers=support)
    thread = client.get(f"/admin/messages/{ali_id}", headers=support)
    answer = client.post(
        f"/admin/messages/{ali_id}", json={"body": "We've unblocked it."}, headers=support
    )

    assert inbox.status_code == 200 and inbox.json()[0]["customer_id"] == ali_id
    assert [m["body"] for m in thread.json()] == ["My card was declined"]
    assert answer.status_code == 201
    assert client.get("/messages", headers=ali).json()[-1]["from_bank"] is True


def test_support_needs_a_two_factor_login_too(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    make_user(SUPPORT)
    cli(["make-support", SUPPORT])

    response = client.get("/admin/messages", headers=password_login(client, SUPPORT))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "two_factor_login_required"


def test_customers_get_403_on_the_support_routes(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")

    assert client.get("/admin/messages", headers=ali).status_code == 403
    assert client.post("/admin/messages/1", json={"body": "hi"}, headers=ali).status_code == 403


def test_staff_are_not_customers_the_bank_can_message(
    client: TestClient, support: Headers, admin: Headers
) -> None:
    support_id = client.get("/auth/me", headers=support).json()["id"]

    response = client.post(f"/admin/messages/{support_id}", json={"body": "hi"}, headers=admin)

    assert response.status_code == 404


def test_the_web_app_learns_the_role(client: TestClient, support: Headers) -> None:
    me = client.get("/auth/me", headers=support).json()

    assert (me["role"], me["is_admin"]) == ("support", False)


def test_granting_support_is_audited_and_admins_keep_working(
    client: TestClient, support: Headers, admin: Headers
) -> None:
    support_id = client.get("/auth/me", headers=support).json()["id"]
    query = {"action": "support.granted", "user_id": support_id}
    audit = client.get("/admin/audit", params=query, headers=admin)

    assert audit.status_code == 200
    assert [entry["action"] for entry in audit.json()] == ["support.granted"]
    assert client.get("/admin/messages", headers=admin).status_code == 200

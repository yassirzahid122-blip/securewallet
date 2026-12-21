"""Names: set at sign-up or later, and shown to others only as "Sara B."."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from tests.integration.conftest import PASSWORD

Headers = dict[str, str]


def _user(client: TestClient, email: str, full_name: str | None = None) -> Headers:
    body = {"email": email, "password": PASSWORD}
    if full_name is not None:
        body["full_name"] = full_name
    assert client.post("/auth/register", json=body).status_code == 201
    response = client.post("/auth/login", data={"username": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _wallet(client: TestClient, headers: Headers) -> int:
    return int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])


def test_name_is_set_at_sign_up_and_can_be_changed(client: TestClient) -> None:
    sara = _user(client, "sara@example.com", "  Sara Bennani ")
    assert client.get("/auth/me", headers=sara).json()["full_name"] == "Sara Bennani"

    response = client.patch("/auth/me", json={"full_name": "Sara El Fassi"}, headers=sara)

    assert response.status_code == 200
    assert response.json()["full_name"] == "Sara El Fassi"


def test_a_name_with_control_characters_is_refused(client: TestClient) -> None:
    sara = _user(client, "sara@example.com")

    for bad in ["", "   ", "Sara\nAdmin", "x" * 81, "Sara\u202eB"]:
        response = client.patch("/auth/me", json={"full_name": bad}, headers=sara)
        assert response.status_code == 422, bad


def test_recipient_check_shows_a_short_name_and_nothing_else(client: TestClient) -> None:
    ali = _user(client, "ali@example.com", "Ali Alaoui")
    sara = _user(client, "sara@example.com", "Sara Bennani")
    sara_wallet = _wallet(client, sara)

    response = client.get(f"/wallets/{sara_wallet}/recipient", headers=ali)

    assert response.status_code == 200
    # No email, balance or status: only what a payer needs to recognise the payee.
    assert response.json() == {"wallet_id": sara_wallet, "currency": "MAD", "name": "Sara B."}


def test_recipient_without_a_name_has_none(client: TestClient) -> None:
    ali = _user(client, "ali@example.com")
    sara_wallet = _wallet(client, _user(client, "sara@example.com"))

    assert client.get(f"/wallets/{sara_wallet}/recipient", headers=ali).json()["name"] is None


def test_unknown_and_system_wallets_are_not_recipients(client: TestClient) -> None:
    ali = _user(client, "ali@example.com")
    with db.get_engine().connect() as connection:
        system_wallet = connection.scalar(text("SELECT id FROM wallets WHERE kind = 'system'"))

    for wallet_id in [system_wallet, 999_999]:
        response = client.get(f"/wallets/{wallet_id}/recipient", headers=ali)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "recipient_not_found"


def test_recipient_lookups_are_rate_limited(client: TestClient, frozen_minute: None) -> None:
    ali = _user(client, "ali@example.com")
    sara_wallet = _wallet(client, _user(client, "sara@example.com", "Sara Bennani"))

    codes = [
        client.get(f"/wallets/{sara_wallet}/recipient", headers=ali).status_code for _ in range(21)
    ]

    assert codes[:20] == [200] * 20
    assert codes[20] == 429


def test_history_shows_the_other_persons_short_name(client: TestClient) -> None:
    ali = _user(client, "ali@example.com", "Ali Alaoui")
    sara = _user(client, "sara@example.com", "Sara Bennani")
    ali_wallet, sara_wallet = _wallet(client, ali), _wallet(client, sara)
    client.post(f"/wallets/{ali_wallet}/deposits", json={"amount": 10_000}, headers=ali)
    client.post(
        "/transfers",
        json={"from_wallet_id": ali_wallet, "to_wallet_id": sara_wallet, "amount": 2_500},
        headers=ali,
    )

    sent, deposit = client.get(f"/wallets/{ali_wallet}/history", headers=ali).json()
    [received] = client.get(f"/wallets/{sara_wallet}/history", headers=sara).json()

    assert sent["counterparty_name"] == "Sara B."
    assert deposit["counterparty_name"] is None
    assert received["counterparty_name"] == "Ali A."

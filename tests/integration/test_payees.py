"""Saved payees: an address book that only its owner can see or change."""

from collections.abc import Callable

from fastapi.testclient import TestClient

Headers = dict[str, str]


def _account(client: TestClient, headers: Headers) -> int:
    return int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])


def test_save_rename_and_remove_a_payee(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    client.patch("/auth/me", json={"full_name": "Sara Bennani"}, headers=sara)
    saras = _account(client, sara)

    added = client.post("/payees", json={"wallet_id": saras, "nickname": "Sara"}, headers=ali)
    payee_id = added.json()["id"]
    renamed = client.patch(f"/payees/{payee_id}", json={"nickname": "My sister"}, headers=ali)
    listed = client.get("/payees", headers=ali).json()
    removed = client.delete(f"/payees/{payee_id}", headers=ali)

    assert added.status_code == 201
    assert added.json()["name"] == "Sara B."  # who really owns the number, as on a review
    assert renamed.json()["nickname"] == "My sister"
    assert [(p["wallet_id"], p["nickname"]) for p in listed] == [(saras, "My sister")]
    assert removed.status_code == 204
    assert client.get("/payees", headers=ali).json() == []


def test_someone_elses_payee_looks_like_it_does_not_exist(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara, eve = (make_user(f"{n}@example.com") for n in ("ali", "sara", "eve"))
    payee = client.post(
        "/payees", json={"wallet_id": _account(client, sara), "nickname": "Sara"}, headers=ali
    ).json()

    renamed = client.patch(f"/payees/{payee['id']}", json={"nickname": "x"}, headers=eve)
    removed = client.delete(f"/payees/{payee['id']}", headers=eve)

    assert (renamed.status_code, removed.status_code) == (404, 404)
    assert client.get("/payees", headers=eve).json() == []
    assert client.get("/payees", headers=ali).json()[0]["nickname"] == "Sara"


def test_refuses_unknown_own_and_duplicate_accounts(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _account(client, ali), _account(client, sara)

    def add(wallet_id: int) -> str:
        body = {"wallet_id": wallet_id, "nickname": "Someone"}
        response = client.post("/payees", json=body, headers=ali)
        return str(response.json().get("error", {}).get("code", response.status_code))

    assert add(999_999) == "invalid_payee_account"
    assert add(alis) == "invalid_payee_account"  # your own account isn't a payee
    assert add(1) == "invalid_payee_account"  # the system wallet isn't a customer
    assert add(saras) == "201"
    assert add(saras) == "payee_exists"


def test_a_nickname_cannot_hide_markup_or_be_empty(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    saras = _account(client, sara)

    for nickname in ["", "   ", "x" * 41, "Mom\u202e"]:
        body = {"wallet_id": saras, "nickname": nickname}
        assert client.post("/payees", json=body, headers=ali).status_code == 422, nickname

"""Money requests: ask, pay once, decline, cancel, and nobody else can touch them."""

import threading
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi.testclient import TestClient

Headers = dict[str, str]


def _open(client: TestClient, headers: Headers, deposit: int = 0) -> int:
    wallet_id = int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])
    if deposit:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": deposit}, headers=headers)
    return wallet_id


def _ask(client: TestClient, headers: Headers, to: int, payer: int, amount: int = 15_000) -> int:
    body = {"to_wallet_id": to, "payer_wallet_id": payer, "amount": amount, "note": "Dinner"}
    response = client.post("/requests", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def _balance(client: TestClient, headers: Headers, wallet_id: int) -> int:
    return int(client.get(f"/wallets/{wallet_id}", headers=headers).json()["balance"])


def test_ali_asks_sara_and_she_pays_from_the_account_she_picks(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    client.patch("/auth/me", json={"full_name": "Ali Alaoui"}, headers=ali)
    alis, saras = _open(client, ali), _open(client, sara, 50_000)
    request_id = _ask(client, ali, alis, saras)

    incoming = client.get("/requests", headers=sara).json()[0]
    paid = client.post(f"/requests/{request_id}/pay", json={"from_wallet_id": saras}, headers=sara)
    outgoing = client.get("/requests", headers=ali).json()[0]

    assert incoming["direction"] == "incoming"
    assert incoming["requester_name"] == "Ali A."  # a short name, never the email
    assert paid.json()["status"] == "paid"
    assert outgoing["direction"] == "outgoing"
    assert outgoing["transfer_id"] == paid.json()["transfer_id"]
    assert _balance(client, ali, alis) == 15_000
    assert _balance(client, sara, saras) == 35_000


def test_a_request_is_paid_once_even_when_paid_twice_at_the_same_moment(
    client: TestClient, make_user: Callable[[str], Headers], live_server: str
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali), _open(client, sara, 100_000)
    request_id = _ask(client, ali, alis, saras)
    barrier = threading.Barrier(5)

    with httpx.Client(base_url=live_server, timeout=60) as http:

        def pay(_: int) -> int:
            barrier.wait()
            body = {"from_wallet_id": saras}
            return http.post(f"/requests/{request_id}/pay", json=body, headers=sara).status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            statuses = list(pool.map(pay, range(5)))

    assert Counter(statuses) == {200: 1, 409: 4}
    assert _balance(client, ali, alis) == 15_000


def test_decline_and_cancel_close_a_request_without_moving_money(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali), _open(client, sara, 50_000)
    declined, cancelled = _ask(client, ali, alis, saras), _ask(client, ali, alis, saras)

    assert client.post(f"/requests/{declined}/decline", headers=sara).json()["status"] == "declined"
    assert client.post(f"/requests/{cancelled}/cancel", headers=ali).json()["status"] == "cancelled"
    late = client.post(f"/requests/{declined}/pay", json={"from_wallet_id": saras}, headers=sara)
    assert late.json()["error"]["code"] == "request_not_pending"
    assert _balance(client, sara, saras) == 50_000


def test_only_the_payer_pays_and_only_the_requester_cancels(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara, eve = (make_user(f"{n}@example.com") for n in ("ali", "sara", "eve"))
    alis, saras, eves = _open(client, ali), _open(client, sara, 50_000), _open(client, eve, 50_000)
    request_id = _ask(client, ali, alis, saras)

    def code(response: httpx.Response) -> str:
        return str(response.json()["error"]["code"])

    # Eve isn't part of it: the request doesn't exist for her.
    assert (
        code(client.post(f"/requests/{request_id}/pay", json={"from_wallet_id": eves}, headers=eve))
        == "request_not_found"
    )
    assert code(client.post(f"/requests/{request_id}/cancel", headers=eve)) == "request_not_found"
    assert client.get("/requests", headers=eve).json() == []
    # Ali can't pay his own request, and Sara can't cancel it for him.
    assert (
        code(client.post(f"/requests/{request_id}/pay", json={"from_wallet_id": alis}, headers=ali))
        == "request_not_found"
    )
    assert code(client.post(f"/requests/{request_id}/cancel", headers=sara)) == "request_not_found"
    # Sara can only pay from her own account.
    assert (
        code(
            client.post(f"/requests/{request_id}/pay", json={"from_wallet_id": eves}, headers=sara)
        )
        == "wallet_not_found"
    )


def test_paying_a_request_follows_the_normal_payment_rules(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali), _open(client, sara, 5_000)
    request_id = _ask(client, ali, alis, saras)

    response = client.post(
        f"/requests/{request_id}/pay", json={"from_wallet_id": saras}, headers=sara
    )

    assert response.json()["error"]["code"] == "insufficient_funds"
    assert client.get("/requests", headers=sara).json()[0]["status"] == "pending"


def test_you_cannot_ask_yourself_or_an_unknown_account(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    checking, other = _open(client, ali), _open(client, ali)

    for payer in (other, 999_999, 1):  # own account, unknown, the system wallet
        body = {"to_wallet_id": checking, "payer_wallet_id": payer, "amount": 100}
        assert (
            client.post("/requests", json=body, headers=ali).json()["error"]["code"]
            == "invalid_payer"
        )

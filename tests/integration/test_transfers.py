from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.services import transfers

Headers = dict[str, str]


@dataclass
class Account:
    headers: Headers
    user_id: int
    wallet_id: int


@pytest.fixture
def open_account(
    client: TestClient, make_user: Callable[[str], Headers]
) -> Callable[[str, int], Account]:
    """Register a user with a MAD wallet holding `balance` centimes."""

    def open_(email: str, balance: int) -> Account:
        headers = make_user(email)
        user_id = client.get("/auth/me", headers=headers).json()["id"]
        wallet_id = client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"]
        if balance:
            response = client.post(
                f"/wallets/{wallet_id}/deposits", json={"amount": balance}, headers=headers
            )
            assert response.status_code == 201
        return Account(headers, user_id, wallet_id)

    return open_


def _send(client: TestClient, sender: Account, to_wallet_id: int, amount: object) -> int:
    response = client.post(
        "/transfers",
        json={"from_wallet_id": sender.wallet_id, "to_wallet_id": to_wallet_id, "amount": amount},
        headers=sender.headers,
    )
    return response.status_code


def _balance(client: TestClient, account: Account) -> int:
    response = client.get(f"/wallets/{account.wallet_id}", headers=account.headers)
    return int(response.json()["balance"])


def _count(sql: str) -> int:
    with db.get_engine().connect() as connection:
        return int(connection.execute(text(sql)).scalar_one())


def test_transfer_moves_money(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali, sara = open_account("ali@example.com", 10_000), open_account("sara@example.com", 0)

    assert _send(client, ali, sara.wallet_id, 2_500) == 201

    assert _balance(client, ali) == 7_500
    assert _balance(client, sara) == 2_500


def test_both_sides_see_the_transfer_in_their_history(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali, sara = open_account("ali@example.com", 10_000), open_account("sara@example.com", 0)
    _send(client, ali, sara.wallet_id, 2_500)

    alis = client.get(f"/wallets/{ali.wallet_id}/history", headers=ali.headers).json()[0]
    saras = client.get(f"/wallets/{sara.wallet_id}/history", headers=sara.headers).json()[0]

    assert (alis["kind"], alis["amount"], alis["counterparty_wallet_id"]) == (
        "transfer_out",
        -2_500,
        sara.wallet_id,
    )
    assert (saras["kind"], saras["amount"], saras["counterparty_wallet_id"]) == (
        "transfer_in",
        2_500,
        ali.wallet_id,
    )
    assert alis["transfer_id"] == saras["transfer_id"]


def test_sending_the_whole_balance_is_allowed(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali, sara = open_account("ali@example.com", 1_000), open_account("sara@example.com", 0)

    assert _send(client, ali, sara.wallet_id, 1_000) == 201
    assert _balance(client, ali) == 0


def test_insufficient_funds_changes_nothing(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali, sara = open_account("ali@example.com", 1_000), open_account("sara@example.com", 0)
    transfers_before = _count("SELECT count(*) FROM transfers")

    assert _send(client, ali, sara.wallet_id, 1_001) == 409

    assert _balance(client, ali) == 1_000
    assert _balance(client, sara) == 0
    assert _count("SELECT count(*) FROM transfers") == transfers_before


def test_same_wallet_is_rejected(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali = open_account("ali@example.com", 1_000)

    assert _send(client, ali, ali.wallet_id, 100) == 422
    assert _balance(client, ali) == 1_000


def test_bad_amounts_are_rejected(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali, sara = open_account("ali@example.com", 1_000), open_account("sara@example.com", 0)

    for bad in (0, -100, 10.5, "100", True):
        assert _send(client, ali, sara.wallet_id, bad) == 422
    assert _balance(client, ali) == 1_000


def test_cannot_spend_from_someone_elses_wallet(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali, sara = open_account("ali@example.com", 5_000), open_account("sara@example.com", 0)
    # Sara puts Ali's wallet as the source: she must not be able to take his money.
    response = client.post(
        "/transfers",
        json={"from_wallet_id": ali.wallet_id, "to_wallet_id": sara.wallet_id, "amount": 5_000},
        headers=sara.headers,
    )

    assert response.status_code == 404
    assert _balance(client, ali) == 5_000


def test_unknown_or_system_recipient_is_rejected(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali = open_account("ali@example.com", 1_000)
    system_wallet_id = _count("SELECT id FROM wallets WHERE kind = 'system'")

    assert _send(client, ali, 999_999, 100) == 404
    assert _send(client, ali, system_wallet_id, 100) == 404
    assert _balance(client, ali) == 1_000


@pytest.mark.parametrize("frozen", ["sender", "recipient"])
def test_frozen_wallets_cannot_send_or_receive(
    client: TestClient, open_account: Callable[[str, int], Account], frozen: str
) -> None:
    ali, sara = open_account("ali@example.com", 1_000), open_account("sara@example.com", 0)
    frozen_id = ali.wallet_id if frozen == "sender" else sara.wallet_id
    with db.get_engine().begin() as connection:
        connection.execute(
            text("UPDATE wallets SET status = 'frozen' WHERE id = :id"), {"id": frozen_id}
        )

    assert _send(client, ali, sara.wallet_id, 100) == 409
    assert _balance(client, ali) == 1_000


def test_transfer_needs_a_token(client: TestClient) -> None:
    body = {"from_wallet_id": 1, "to_wallet_id": 2, "amount": 100}
    assert client.post("/transfers", json=body).status_code == 401


# --- Concurrency: many transfers at the same moment, each in its own DB session ---------


def _transfer_in_own_session(user_id: int, from_id: int, to_id: int, amount: int) -> str:
    """Run one transfer the way a request does, and report how it ended."""
    with db.get_sessionmaker()() as session:
        try:
            transfers.transfer(session, user_id, from_id, to_id, amount)
        except transfers.InsufficientFundsError:
            return "insufficient"
    return "ok"


def test_parallel_transfers_never_overspend(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    """20 transfers of 1.00 MAD at once from a wallet holding 10.00 MAD.

    Without the row lock, several could read "balance 1000" at the same time and all
    succeed, leaving a negative balance. With it, they queue: exactly 10 succeed.
    """
    ali, sara = open_account("ali@example.com", 1_000), open_account("sara@example.com", 0)

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(
            pool.map(
                lambda _: _transfer_in_own_session(ali.user_id, ali.wallet_id, sara.wallet_id, 100),
                range(20),
            )
        )

    assert Counter(results) == {"ok": 10, "insufficient": 10}
    assert _balance(client, ali) == 0
    assert _balance(client, sara) == 1_000


def test_opposite_transfers_at_once_do_not_deadlock(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    """200 transfers at once, half A->B and half B->A.

    If each locked "its own" wallet first, A->B and B->A could each hold one lock and wait
    for the other forever (PostgreSQL would then kill one with a deadlock error, which
    would make this test fail). Locking lowest id first means that cannot happen.
    """
    ali, sara = open_account("ali@example.com", 5_000), open_account("sara@example.com", 5_000)
    jobs = [
        (ali.user_id, ali.wallet_id, sara.wallet_id)
        if i % 2 == 0
        else (sara.user_id, sara.wallet_id, ali.wallet_id)
        for i in range(200)
    ]

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda job: _transfer_in_own_session(*job, 50), jobs))

    assert set(results) <= {"ok", "insufficient"}  # no deadlock or other error
    a, b = _balance(client, ali), _balance(client, sara)
    assert a >= 0 and b >= 0
    assert a + b == 10_000  # money only moved, none created or lost


def test_a_note_travels_with_the_transfer_to_both_sides(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali = open_account("ali@example.com", 10_000)
    sara = open_account("sara@example.com", 0)

    response = client.post(
        "/transfers",
        json={
            "from_wallet_id": ali.wallet_id,
            "to_wallet_id": sara.wallet_id,
            "amount": 2_500,
            "note": "  Dinner at Café Clock ",
        },
        headers=ali.headers,
    )

    assert response.status_code == 201
    assert response.json()["note"] == "Dinner at Café Clock"
    sent = client.get(f"/wallets/{ali.wallet_id}/history", headers=ali.headers).json()[0]
    received = client.get(f"/wallets/{sara.wallet_id}/history", headers=sara.headers).json()[0]
    assert sent["note"] == received["note"] == "Dinner at Café Clock"


@pytest.mark.parametrize("note", ["", "x" * 141, "Rent\r\nfrom_wallet_id: 1"])
def test_bad_notes_are_refused_and_move_no_money(
    client: TestClient, open_account: Callable[[str, int], Account], note: str
) -> None:
    ali = open_account("ali@example.com", 10_000)
    sara = open_account("sara@example.com", 0)

    response = client.post(
        "/transfers",
        json={
            "from_wallet_id": ali.wallet_id,
            "to_wallet_id": sara.wallet_id,
            "amount": 2_500,
            "note": note,
        },
        headers=ali.headers,
    )

    assert response.status_code == 422
    assert _balance(client, ali) == 10_000


def test_moving_money_between_your_own_accounts(
    client: TestClient, open_account: Callable[[str, int], Account]
) -> None:
    ali = open_account("ali@example.com", 10_000)
    savings = client.post(
        "/wallets", json={"currency": "MAD", "account_type": "savings"}, headers=ali.headers
    ).json()["id"]

    response = client.post(
        "/transfers",
        json={
            "from_wallet_id": ali.wallet_id,
            "to_wallet_id": savings,
            "amount": 4_000,
            "note": "Monthly saving",
        },
        headers=ali.headers,
    )

    assert response.status_code == 201
    assert _balance(client, ali) == 6_000
    assert client.get(f"/wallets/{savings}", headers=ali.headers).json()["balance"] == 4_000
    # The same two-entry rule as any transfer: the money only moved.
    assert (
        _count(
            "SELECT sum(amount) FROM ledger_entries WHERE amount > 0 AND transfer_id IN "
            "(SELECT id FROM transfers WHERE kind = 'transfer')"
        )
        == 4_000
    )

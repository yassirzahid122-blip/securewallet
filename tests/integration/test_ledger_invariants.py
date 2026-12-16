"""Phase 1 "Done when": after any set of transfers, the ledger sums to the total deposited.

Each run plays 150 random operations through the real API (deposits, transfers, and
transfers that must be refused), while keeping a plain Python model of what every
balance should be. Then it checks the ledger in the database against the rules.
Fixed seeds make every run repeatable: a failing seed can be replayed exactly.
"""

import random
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.config import get_settings

Headers = dict[str, str]
USERS = 5
OPERATIONS = 150


def _sql(query: str) -> list[tuple[int, ...]]:
    with db.get_engine().connect() as connection:
        return [tuple(row) for row in connection.execute(text(query)).all()]


@pytest.fixture(autouse=True)
def no_security_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """This test is about the ledger. Moving a whole balance can pass the 2FA threshold,
    and 150 operations can pass the transfer rate limit. Both have their own tests, so
    they are lifted out of the way here."""
    monkeypatch.setattr(get_settings(), "large_transfer_amount", 10**12)
    monkeypatch.setattr(get_settings(), "transfers_per_minute", 10**6)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_ledger_always_sums_to_total_deposited(
    client: TestClient, make_user: Callable[[str], Headers], seed: int
) -> None:
    rng = random.Random(seed)
    headers = [make_user(f"user{i}@example.com") for i in range(USERS)]
    wallets = [
        client.post("/wallets", json={"currency": "MAD"}, headers=h).json()["id"] for h in headers
    ]
    expected = dict.fromkeys(wallets, 0)  # the model: what each balance should be
    total_deposited = 0

    for _ in range(OPERATIONS):
        user = rng.randrange(USERS)
        roll = rng.random()

        if roll < 0.25:  # deposit
            amount = rng.randint(1, 50_000)
            response = client.post(
                f"/wallets/{wallets[user]}/deposits", json={"amount": amount}, headers=headers[user]
            )
            assert response.status_code == 201
            expected[wallets[user]] += amount
            total_deposited += amount
            continue

        target = rng.randrange(USERS)
        source_wallet = wallets[user]
        if roll < 0.30:  # try to spend from someone else's wallet: must be refused
            source_wallet = wallets[(user + 1) % USERS]
        # Sometimes more than the balance, sometimes the exact balance.
        amount = rng.choice(
            [rng.randint(1, 30_000), expected[wallets[user]], expected[wallets[user]] + 1]
        )
        response = client.post(
            "/transfers",
            json={
                "from_wallet_id": source_wallet,
                "to_wallet_id": wallets[target],
                "amount": amount,
            },
            headers=headers[user],
        )

        should_succeed = (
            source_wallet == wallets[user]
            and target != user
            and 0 < amount <= expected[wallets[user]]
        )
        if should_succeed:
            assert response.status_code == 201, response.text
            expected[wallets[user]] -= amount
            expected[wallets[target]] += amount
        else:
            assert response.status_code in (404, 409, 422), response.text

    # 1. User balances add up to exactly what was deposited: nothing created or lost.
    actual = {
        w: client.get(f"/wallets/{w}", headers=h).json()["balance"]
        for w, h in zip(wallets, headers, strict=True)
    }
    assert sum(actual.values()) == total_deposited

    # 2. Every balance matches the model, and none is negative.
    assert actual == expected
    assert min(actual.values()) >= 0

    # 3. The whole ledger, system wallet included, sums to 0.
    assert _sql("SELECT coalesce(sum(amount), 0) FROM ledger_entries") == [(0,)]
    assert _sql(
        "SELECT -sum(e.amount) FROM ledger_entries e "
        "JOIN wallets w ON w.id = e.wallet_id WHERE w.kind = 'system'"
    ) == [(total_deposited,)]

    # 4. Every transfer has exactly two entries, and they sum to 0.
    broken = _sql(
        "SELECT t.id FROM transfers t LEFT JOIN ledger_entries e ON e.transfer_id = t.id "
        "GROUP BY t.id HAVING count(e.id) <> 2 OR sum(e.amount) <> 0"
    )
    assert broken == []

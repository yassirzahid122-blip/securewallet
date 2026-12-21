"""Monthly PDF statements: numbers from the ledger, and only for your own accounts."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app import db
from app.services import statements, transfers
from app.services.insights import current_month, month_bounds

Headers = dict[str, str]


def _open(client: TestClient, headers: Headers, deposit: int = 0) -> int:
    wallet_id = int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])
    if deposit:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": deposit}, headers=headers)
    return wallet_id


def _id(client: TestClient, headers: Headers) -> int:
    return int(client.get("/auth/me", headers=headers).json()["id"])


def test_a_statement_starts_from_last_months_balance_and_adds_up(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    client.patch("/auth/me", json={"full_name": "Sara Bennani"}, headers=sara)
    alis, saras = _open(client, ali, 100_000), _open(client, sara)
    ali_id = _id(client, ali)
    month = current_month()
    last_month = month_bounds(month)[0] - timedelta(days=1)
    with db.get_sessionmaker()() as session:
        # Backdated through the service (the parameter no route accepts), like the seed.
        transfers.transfer(session, ali_id, alis, saras, 30_000, note="Rent", at=last_month)
    client.post(
        "/transfers",
        json={"from_wallet_id": alis, "to_wallet_id": saras, "amount": 12_550, "note": "Dinner"},
        headers=ali,
    )

    with db.get_sessionmaker()() as session:
        built = statements.build(session, ali_id, alis, month)

    # The deposit was made today, before last month's payment was backdated, so only the
    # backdated payment falls before this month.
    assert built.opening == -30_000
    assert [(line.description, line.amount) for line in built.lines] == [
        ("Deposit", 100_000),
        ("Transfer to Sara B.: Dinner", -12_550),
    ]
    assert built.closing == built.opening + built.money_in - built.money_out == 57_450
    assert built.closing == client.get(f"/wallets/{alis}", headers=ali).json()["balance"]


def test_the_statement_download_is_a_pdf(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    alis = _open(client, ali, 100_000)
    month = datetime.now(UTC).strftime("%Y-%m")

    response = client.get(f"/wallets/{alis}/statement", params={"month": month}, headers=ali)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert f'filename="atlas-{alis:04d}-{month}.pdf"' in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF")


def test_no_statement_for_someone_elses_account_or_a_bad_month(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, eve = make_user("ali@example.com"), make_user("eve@example.com")
    alis = _open(client, ali)

    stolen = client.get(f"/wallets/{alis}/statement", params={"month": "2026-12"}, headers=eve)
    bad = client.get(f"/wallets/{alis}/statement", params={"month": "26-12"}, headers=ali)

    assert stolen.status_code == 404
    assert bad.status_code == 422

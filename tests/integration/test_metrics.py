"""Prometheus metrics: off unless asked for, labelled by route template, money in centimes."""

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app.config import get_settings
from app.main import create_app

Headers = dict[str, str]


def value(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


@pytest.fixture
def metrics_client() -> Iterator[TestClient]:
    """The API built with METRICS_ENABLED=true, as Docker Compose runs it."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("METRICS_ENABLED", "true")
        get_settings.cache_clear()
        yield TestClient(create_app())
    get_settings.cache_clear()  # back to the settings without the variable


def test_metrics_are_off_by_default(client: TestClient) -> None:
    assert client.get("/metrics").status_code == 404


def test_requests_are_counted_by_route_template_not_by_id(
    metrics_client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    template = {"method": "GET", "route": "/wallets/{wallet_id}", "status": "404"}
    before = value("securewallet_http_requests_total", **template)

    for wallet_id in (999_001, 999_002, 999_003):
        metrics_client.get(f"/wallets/{wallet_id}", headers=ali)
    text = metrics_client.get("/metrics").text

    assert value("securewallet_http_requests_total", **template) == before + 3
    assert "999001" not in text  # no series per id
    assert "securewallet_http_request_duration_seconds_bucket" in text


def test_money_moved_is_counted_in_centimes(
    metrics_client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis = metrics_client.post("/wallets", json={"currency": "MAD"}, headers=ali).json()["id"]
    saras = metrics_client.post("/wallets", json={"currency": "MAD"}, headers=sara).json()["id"]
    metrics_client.post(
        f"/wallets/{alis}/deposits",
        json={"amount": 50_000},
        headers={**ali, "Idempotency-Key": "metrics-deposit"},
    )
    before = value("securewallet_money_moved_centimes_total", kind="transfer")
    count = value("securewallet_movements_total", kind="transfer")

    response = metrics_client.post(
        "/transfers",
        json={"from_wallet_id": alis, "to_wallet_id": saras, "amount": 12_345},
        headers={**ali, "Idempotency-Key": "metrics-transfer"},
    )

    assert response.status_code == 201
    assert value("securewallet_money_moved_centimes_total", kind="transfer") == before + 12_345
    assert value("securewallet_movements_total", kind="transfer") == count + 1


def test_failed_logins_are_counted(
    metrics_client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    make_user("ali@example.com")
    before = value("securewallet_security_events_total", event="login_failed")

    metrics_client.post("/auth/login", data={"username": "ali@example.com", "password": "nope"})
    metrics_client.post("/auth/login", data={"username": "who@example.com", "password": "nope"})

    assert value("securewallet_security_events_total", event="login_failed") == before + 2


def test_known_series_start_at_zero_so_the_first_event_shows(
    metrics_client: TestClient,
) -> None:
    text = metrics_client.get("/metrics").text

    assert 'securewallet_fraud_alerts_total{rule="new_device_large_transfer"}' in text
    assert 'securewallet_security_events_total{event="refresh_token_reused"}' in text
    assert 'securewallet_checks_reviewed_total{outcome="rejected"}' in text

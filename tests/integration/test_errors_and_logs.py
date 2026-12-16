import json
import logging
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.logs import JsonFormatter, request_id_var
from app.services import transfers

Headers = dict[str, str]


def _error(response_json: dict[str, dict[str, object]]) -> dict[str, object]:
    return response_json["error"]


@pytest.fixture
def funded(client: TestClient, make_user: Callable[[str], Headers]) -> tuple[Headers, int, int]:
    """Ali with 10.00 MAD, and Sara's empty wallet id."""
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis = client.post("/wallets", json={"currency": "MAD"}, headers=ali).json()["id"]
    saras = client.post("/wallets", json={"currency": "MAD"}, headers=sara).json()["id"]
    client.post(f"/wallets/{alis}/deposits", json={"amount": 1_000}, headers=ali)
    return ali, alis, saras


@pytest.mark.parametrize(
    ("request_args", "status", "code"),
    [
        (("GET", "/wallets"), 401, "not_authenticated"),
        (("GET", "/no/such/route"), 404, "not_found"),
        (("DELETE", "/health"), 405, "method_not_allowed"),
        (("POST", "/auth/register", {"email": "x", "password": "y"}), 422, "validation_error"),
    ],
)
def test_framework_errors_use_the_same_shape(
    client: TestClient, request_args: tuple[object, ...], status: int, code: str
) -> None:
    method, url, *body = request_args
    response = client.request(str(method), str(url), json=body[0] if body else None)

    assert response.status_code == status
    error = _error(response.json())
    assert error["code"] == code
    assert error["message"]
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_business_errors_have_stable_codes(
    client: TestClient, funded: tuple[Headers, int, int]
) -> None:
    ali, alis, saras = funded

    too_much = client.post(
        "/transfers",
        json={"from_wallet_id": alis, "to_wallet_id": saras, "amount": 5_000},
        headers=ali,
    )
    missing = client.get("/wallets/999999", headers=ali)
    bad_token = client.get("/wallets", headers={"Authorization": "Bearer junk"})

    assert (too_much.status_code, _error(too_much.json())["code"]) == (409, "insufficient_funds")
    assert (missing.status_code, _error(missing.json())["code"]) == (404, "wallet_not_found")
    assert (bad_token.status_code, _error(bad_token.json())["code"]) == (401, "invalid_token")
    assert bad_token.headers["WWW-Authenticate"] == "Bearer"


def test_validation_errors_name_the_field_but_never_echo_the_input(client: TestClient) -> None:
    secret = "short-pw"
    response = client.post("/auth/register", json={"email": "ali@example.com", "password": secret})

    assert response.status_code == 422
    details = _error(response.json())["details"]
    assert details == [{"field": "body.password", "message": details[0]["message"]}]  # type: ignore[index]
    assert secret not in response.text


def test_request_id_is_created_or_reused_safely(client: TestClient) -> None:
    created = client.get("/health")
    reused = client.get("/health", headers={"X-Request-ID": "trace-from-mobile-app-42"})
    unsafe = client.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})

    assert len(created.headers["X-Request-ID"]) == 32
    assert reused.headers["X-Request-ID"] == "trace-from-mobile-app-42"
    assert unsafe.headers["X-Request-ID"] not in ("bad id\nwith newline", "")


def test_every_log_line_of_a_request_carries_its_id(
    client: TestClient, funded: tuple[Headers, int, int], caplog: pytest.LogCaptureFixture
) -> None:
    ali, alis, saras = funded
    caplog.set_level(logging.INFO)

    response = client.post(
        "/transfers",
        json={"from_wallet_id": alis, "to_wallet_id": saras, "amount": 250},
        headers={**ali, "X-Request-ID": "req-transfer-1"},
    )

    assert response.status_code == 201
    mine = [r for r in caplog.records if getattr(r, "request_id", None) == "req-transfer-1"]
    messages = {r.getMessage() for r in mine}
    assert "transfer completed" in messages  # written deep in the service layer
    access = next(r for r in mine if r.name == "securewallet.access")
    assert (access.method, access.path, access.status) == ("POST", "/transfers", 201)  # type: ignore[attr-defined]
    assert access.duration_ms >= 0  # type: ignore[attr-defined]


def test_crash_returns_a_clean_500_and_logs_the_traceback(
    client: TestClient,
    funded: tuple[Headers, int, int],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ali, alis, saras = funded

    def explode(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database password is hunter2")  # an internal detail

    monkeypatch.setattr(transfers, "transfer", explode)

    response = client.post(
        "/transfers", json={"from_wallet_id": alis, "to_wallet_id": saras, "amount": 1}, headers=ali
    )

    assert response.status_code == 500
    error = _error(response.json())
    assert error["code"] == "internal_error"
    assert "hunter2" not in response.text  # no internals leak to the client
    logged = next(r for r in caplog.records if r.name == "securewallet.errors")
    assert logged.request_id == error["request_id"]  # type: ignore[attr-defined]
    assert logged.exc_info is not None  # the full traceback is in the log


def test_log_lines_are_json_with_the_request_id() -> None:
    token = request_id_var.set("req-123")
    try:
        record = logging.makeLogRecord({"name": "securewallet.access", "msg": "GET /health 200"})
    finally:
        request_id_var.reset(token)
    record.status = 200

    line = json.loads(JsonFormatter().format(record))

    assert line["message"] == "GET /health 200"
    assert line["status"] == 200
    assert line["request_id"] == "req-123"

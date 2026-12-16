import pytest
from fastapi.testclient import TestClient

from app.api import security_headers
from app.config import Settings
from app.main import app

client = TestClient(app)


def test_every_response_has_security_headers() -> None:
    headers = client.get("/health").headers

    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"


def test_error_responses_have_them_too() -> None:
    response = client.get("/no-such-route")

    assert response.status_code == 404
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_swagger_page_can_still_load_its_scripts() -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers


def test_hsts_only_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "Strict-Transport-Security" not in client.get("/health").headers

    production = Settings(_env_file=None, app_env="production")
    monkeypatch.setattr(security_headers, "get_settings", lambda: production)

    hsts = client.get("/health").headers["Strict-Transport-Security"]
    assert hsts == "max-age=31536000; includeSubDomains"

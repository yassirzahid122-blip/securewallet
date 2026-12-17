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
    # Only a frame rule: no default-src, which would block Swagger's scripts.
    assert response.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_docs_can_be_framed_by_the_listed_site_only(monkeypatch: pytest.MonkeyPatch) -> None:
    space = Settings(_env_file=None, docs_frame_ancestors="https://huggingface.co")
    monkeypatch.setattr(security_headers, "get_settings", lambda: space)

    docs = client.get("/docs").headers
    api = client.get("/health").headers

    assert docs["Content-Security-Policy"] == "frame-ancestors https://huggingface.co"
    assert "X-Frame-Options" not in docs  # it can't name a site, so it would block the frame
    assert api["X-Frame-Options"] == "DENY"  # the API itself is never framed


def test_hsts_only_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "Strict-Transport-Security" not in client.get("/health").headers

    production = Settings(_env_file=None, app_env="production")
    monkeypatch.setattr(security_headers, "get_settings", lambda: production)

    hsts = client.get("/health").headers["Strict-Transport-Security"]
    assert hsts == "max-age=31536000; includeSubDomains"

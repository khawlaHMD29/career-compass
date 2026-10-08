"""CORS regressions for Vite's local development ports."""

from fastapi.testclient import TestClient

from api import app


client = TestClient(app)
PREFLIGHT_HEADERS = {
    "Access-Control-Request-Method": "POST",
    "Access-Control-Request-Headers": "content-type,x-thread-id",
}


def test_vite_fallback_port_is_allowed_on_loopback() -> None:
    response = client.options(
        "/api/profile/analyze",
        headers={"Origin": "http://localhost:5174", **PREFLIGHT_HEADERS},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5174"


def test_non_loopback_origin_remains_blocked() -> None:
    response = client.options(
        "/api/profile/analyze",
        headers={"Origin": "https://example.com", **PREFLIGHT_HEADERS},
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers

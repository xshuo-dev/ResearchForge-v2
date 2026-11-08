"""Health, readiness, security headers and body limits (P5-02, P5-17)."""

from __future__ import annotations


def test_health_reports_settings_without_secrets(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["settings"]["environment"] == "test"
    assert body["settings"]["debug"] is False
    assert body["settings"]["master_key_bytes"] == 32
    # The health payload may describe the key's length, never its material.
    assert "master_key\"" not in response.text
    assert "master_key\":" not in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_readyz_lists_real_tables(client):
    response = client.get("/readyz")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert {"app_user", "workspace", "membership", "device", "event_envelope"} <= set(body["tables"])


def test_openapi_is_served_when_docs_enabled(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/healthz" in paths and "/v1/auth/login" in paths


def test_oversized_body_is_refused(client):
    payload = {"email": "a" * 2000 + "@example.test", "password": "x" * 10}
    response = client.post("/v1/auth/register", json=payload, headers={"content-length": "2000000"})
    assert response.status_code == 413
    assert "too large" in response.json()["error"]["message"]


def test_unknown_route_is_404(client):
    assert client.get("/v1/nope").status_code == 404


def test_unsafe_method_requires_csrf(client):
    response = client.post("/v1/devices/pairing", json={})
    assert response.status_code == 403
    assert "csrf" in response.json()["error"]["message"]


def test_csrf_mismatch_is_refused(client):
    client.cookies.set("rf_csrf", "cookie-value")
    response = client.post(
        "/v1/devices/pairing", json={}, headers={"x-rf-csrf": "different-value"}
    )
    assert response.status_code == 403


def test_disallowed_origin_is_refused(client):
    client.cookies.set("rf_csrf", "token")
    response = client.post(
        "/v1/devices/pairing",
        json={},
        headers={"x-rf-csrf": "token", "origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert "origin" in response.json()["error"]["message"]


def test_allowed_origin_gets_cors_headers(client):
    client.cookies.set("rf_csrf", "token")
    response = client.post(
        "/v1/devices/pairing",
        json={},
        headers={"x-rf-csrf": "token", "origin": "http://localhost:5173"},
    )
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert response.headers["vary"] == "origin"


def test_unauthenticated_workspace_read_is_401(client):
    response = client.get("/v1/workspaces")
    assert response.status_code == 401

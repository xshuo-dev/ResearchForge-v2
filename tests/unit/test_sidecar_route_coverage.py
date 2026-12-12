"""Coverage tests for sidecar route handlers extracted from Sidecar.handle.

These exercise the real handler functions with lightweight server/store doubles;
no HTTP server is started. They target the previously 0%-covered route modules.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from runtime.sidecar import routes_health, routes_audit, routes_settings


class FakeStore:
    def __init__(self) -> None:
        self.settings: dict[str, str] = {}
        self.audit_entries: list[tuple[str, str]] = []

    def set_setting(self, key: str, value: str) -> None:
        self.settings[key] = value

    def get_setting(self, key: str) -> str:
        return self.settings.get(key, "")

    def audit(self, action: str, detail: str) -> None:
        self.audit_entries.append((action, detail))

    def audit_tail(self, limit: int) -> list[dict]:
        return [{"action": a, "detail": d} for a, d in self.audit_entries[-limit:]]


class FakeServer:
    def __init__(self) -> None:
        self.store = FakeStore()
        self.root = "/tmp/workspaces"

    def _json(self, body: bytes) -> dict:
        return json.loads(body.decode("utf-8") or "{}")


class TestHealthRoute:
    def test_get_health(self) -> None:
        server = FakeServer()
        status, payload = routes_health.handle_health(
            server, "GET", ["/", "health"], {}, b""
        )
        assert status == 200
        assert payload["ok"] is True
        assert payload["workspaces"] == "/tmp/workspaces"
        assert "version" in payload and "schema" in payload

    @pytest.mark.parametrize("method,parts", [
        ("POST", ["/", "health"]),
        ("GET", ["/", "other"]),
        ("GET", ["/"]),
    ])
    def test_health_no_match(self, method: str, parts: list[str]) -> None:
        assert routes_health.handle_health(FakeServer(), method, parts, {}, b"") is None


class TestAuditRoute:
    def test_post_audit(self) -> None:
        server = FakeServer()
        body = json.dumps({"action": "x" * 100, "detail": "detail"}).encode()
        status, payload = routes_audit.handle_audit(
            server, "POST", ["/", "audit"], {}, body
        )
        assert status == 200 and payload["ok"] is True
        assert server.store.audit_entries[0][0] == "x" * 80  # truncated to 80

    def test_get_audit(self) -> None:
        server = FakeServer()
        server.store.audit("a", "1")
        server.store.audit("b", "2")
        status, payload = routes_audit.handle_audit(
            server, "GET", ["/", "audit"], {"limit": ["1"]}, b""
        )
        assert status == 200
        assert len(payload["entries"]) == 1

    def test_get_audit_clamps_limit(self) -> None:
        server = FakeServer()
        status, payload = routes_audit.handle_audit(
            server, "GET", ["/", "audit"], {"limit": ["999999"]}, b""
        )
        assert status == 200

    def test_no_match(self) -> None:
        assert routes_audit.handle_audit(FakeServer(), "DELETE", ["/", "audit"], {}, b"") is None


class TestSettingsRoute:
    def test_put_settings(self) -> None:
        server = FakeServer()
        body = json.dumps({"key": "theme", "value": "dark"}).encode()
        status, payload = routes_settings.handle_settings(
            server, "PUT", ["/", "settings"], {}, body
        )
        assert status == 200
        assert payload == {"key": "theme", "value": "dark"}
        assert server.store.audit_entries

    def test_put_settings_missing_key(self) -> None:
        server = FakeServer()
        body = json.dumps({"value": "dark"}).encode()
        status, payload = routes_settings.handle_settings(
            server, "PUT", ["/", "settings"], {}, body
        )
        assert status == 400
        assert "key" in payload["error"]

    def test_no_match(self) -> None:
        assert routes_settings.handle_settings(FakeServer(), "GET", ["/", "settings"], {}, b"") is None

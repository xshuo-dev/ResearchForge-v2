"""Tests for provider registry routes (Magpie-style pooling API)."""
from __future__ import annotations

import json
from http import HTTPStatus

from runtime.sidecar import routes_provider


class FakeStore:
    def __init__(self) -> None:
        self.settings: dict[str, str] = {
            "llm.provider": "deepseek",
            "llm.base_url": "https://api.deepseek.com",
            "llm.model": "deepseek-flash",
        }
        self.audits: list = []

    def set_setting(self, key: str, value: str) -> None:
        self.settings[key] = value

    def get_setting(self, key: str, default: str = "") -> str:
        return self.settings.get(key, default)

    def audit(self, action: str, detail: dict) -> None:
        self.audits.append((action, detail))


class FakeSecrets:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def put(self, server: str, name: str, value: str) -> None:
        self.data[(server, name)] = value

    def get(self, server: str, name: str) -> str | None:
        return self.data.get((server, name))

    def forget(self, server: str, name: str) -> bool:
        key = (server, name)
        existed = key in self.data
        self.data.pop(key, None)
        return existed


class FakeServer:
    def __init__(self) -> None:
        self.store = FakeStore()
        self.secrets = FakeSecrets()

    def _json(self, body: bytes) -> dict:
        return json.loads(body.decode("utf-8") or "{}")


def call(s, method, parts, body=b"{}"):
    return routes_provider.handle(s, method, parts, {}, body)


def test_get_registry_legacy():
    s = FakeServer()
    status, payload = call(s, "GET", ["", "providers"])
    assert status == HTTPStatus.OK
    assert len(payload["providers"]) == 1
    assert payload["providers"][0]["id"] == "deepseek"
    assert len(payload["accounts"]) == 1


def test_add_provider_route():
    s = FakeServer()
    status, payload = call(s, "POST", ["", "providers"], json.dumps({
        "name": "My Relay", "baseUrl": "https://my.api/v1", "protocol": "openai",
        "models": ["m1", "m2"],
    }).encode())
    assert status == HTTPStatus.OK
    assert payload["provider"]["id"] == "my-relay"
    assert payload["provider"]["models"] == ["m1", "m2"]


def test_add_provider_bad_protocol():
    s = FakeServer()
    status, _ = call(s, "POST", ["", "providers"], json.dumps({
        "name": "X", "baseUrl": "https://x", "protocol": "bogus",
    }).encode())
    assert status == HTTPStatus.BAD_REQUEST


def test_activate_provider_route():
    s = FakeServer()
    call(s, "POST", ["", "providers"], json.dumps({"name": "P2", "baseUrl": "https://p2", "protocol": "openai"}).encode())
    status, payload = call(s, "POST", ["", "providers", "p2", "activate"])
    assert status == HTTPStatus.OK
    assert payload["activeProviderId"] == "p2"


def test_add_and_activate_account_route():
    s = FakeServer()
    call(s, "POST", ["", "providers"], json.dumps({"name": "P", "baseUrl": "https://p", "protocol": "openai"}).encode())
    status, payload = call(s, "POST", ["", "providers", "p", "accounts"], json.dumps({
        "label": "main", "apiKey": "sk-12345678",
    }).encode())
    assert status == HTTPStatus.OK
    aid = payload["account"]["id"]
    assert s.secrets.get("llm-account", aid) == "sk-12345678"
    status, _ = call(s, "POST", ["", "providers", "p", "accounts", aid, "activate"])
    assert status == HTTPStatus.OK


def test_set_selected_models_route():
    s = FakeServer()
    call(s, "POST", ["", "providers"], json.dumps({
        "name": "P", "baseUrl": "https://p", "protocol": "openai", "models": ["m1", "m2"],
    }).encode())
    status, payload = call(s, "POST", ["", "providers", "p", "models"], json.dumps({
        "models": ["m2"],
    }).encode())
    assert status == HTTPStatus.OK
    assert payload["provider"]["selectedModels"] == ["m2"]


def test_unknown_registry_route():
    s = FakeServer()
    status, _ = call(s, "GET", ["", "providers", "ghost", "bogus"])
    assert status == HTTPStatus.NOT_FOUND


def test_test_model_route_path_and_model_id(monkeypatch):
    """Regression: /providers/{pid}/accounts/{aid}/models/{model}/test is 6 segments."""
    from runtime.sidecar import routes_llm_registry as rr

    s = FakeServer()
    call(s, "POST", ["", "providers"], json.dumps({
        "name": "P", "baseUrl": "https://p", "protocol": "openai", "models": ["m1"],
    }).encode())
    acc = call(s, "POST", ["", "providers", "p", "accounts"], json.dumps({
        "label": "main", "apiKey": "sk-12345678",
    }).encode())[1]["account"]

    captured = {}
    def fake_test(provider, account, key, model):
        captured.update(model=model, key=key, account=account["id"])
        return HTTPStatus.OK, {"ok": True}
    monkeypatch.setattr(rr, "_test_one", fake_test)

    status, payload = call(
        s, "POST",
        ["", "providers", "p", "accounts", acc["id"], "models", "m1", "test"],
        b"{}",
    )
    assert status == HTTPStatus.OK
    assert captured["model"] == "m1"
    assert captured["key"] == "sk-12345678"

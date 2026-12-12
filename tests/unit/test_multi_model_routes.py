"""Tests for multi-model provider management routes (Magpie-style model list)."""
from __future__ import annotations

import json
from http import HTTPStatus

from runtime.sidecar import routes_provider


class FakeStore:
    def __init__(self) -> None:
        self.settings: dict[str, str] = {"llm.model": "deepseek-chat"}
        self.audits: list[tuple[str, dict]] = []

    def set_setting(self, key: str, value: str) -> None:
        self.settings[key] = value

    def get_setting(self, key: str, default: str = "") -> str:
        return self.settings.get(key, default)

    def audit(self, action: str, detail: dict) -> None:
        self.audits.append((action, detail))


class FakeServer:
    def __init__(self) -> None:
        self.store = FakeStore()

    def _json(self, body: bytes) -> dict:
        return json.loads(body.decode("utf-8") or "{}")

    def _provider_models(self) -> list[str]:
        # Mirror the real server helper for the route tests.
        active = self.store.get_setting("llm.model", "").strip()
        try:
            raw = self.store.get_setting("llm.models", "").strip()
            models = json.loads(raw) if raw else []
        except (ValueError, TypeError):
            models = []
        if not isinstance(models, list):
            models = []
        clean: list[str] = []
        for value in models:
            name = str(value).strip()
            if name and name not in clean:
                clean.append(name)
        if active:
            if active in clean:
                clean.remove(active)
            clean.insert(0, active)
        return clean

    def _provider_payload(self) -> dict:
        return {"provider": {"model": self.store.get_setting("llm.model", ""),
                             "models": self._provider_models()}}


def call(server, method, parts, body=b"{}"):
    return routes_provider.handle(server, method, parts, {}, body)


def test_add_model():
    s = FakeServer()
    status, payload = call(s, "POST", ["", "provider", "models"],
                           json.dumps({"model": "deepseek-reasoner", "activate": False}).encode())
    assert status == HTTPStatus.OK
    assert "deepseek-reasoner" in s._provider_models()
    assert s.store.get_setting("llm.model") == "deepseek-chat"  # not activated


def test_add_model_and_activate():
    s = FakeServer()
    call(s, "POST", ["", "provider", "models"],
         json.dumps({"model": "gpt-4o", "activate": True}).encode())
    assert s.store.get_setting("llm.model") == "gpt-4o"
    assert s._provider_models()[0] == "gpt-4o"  # active first


def test_add_model_requires_id():
    s = FakeServer()
    status, payload = call(s, "POST", ["", "provider", "models"], b"{}")
    assert status == HTTPStatus.BAD_REQUEST
    assert "required" in payload["error"]


def test_activate_existing_model():
    s = FakeServer()
    call(s, "POST", ["", "provider", "models"], json.dumps({"model": "m2"}).encode())
    status, _ = call(s, "POST", ["", "provider", "model", "activate"], json.dumps({"model": "m2"}).encode())
    assert status == HTTPStatus.OK
    assert s.store.get_setting("llm.model") == "m2"


def test_activate_unknown_model_rejected():
    s = FakeServer()
    status, payload = call(s, "POST", ["", "provider", "model", "activate"], json.dumps({"model": "nope"}).encode())
    assert status == HTTPStatus.BAD_REQUEST


def test_delete_model():
    s = FakeServer()
    call(s, "POST", ["", "provider", "models"], json.dumps({"model": "m2"}).encode())
    status, _ = call(s, "DELETE", ["", "provider", "models", "m2"])
    assert status == HTTPStatus.OK
    assert "m2" not in s._provider_models()


def test_cannot_delete_active_model():
    s = FakeServer()
    status, payload = call(s, "DELETE", ["", "provider", "models", "deepseek-chat"])
    assert status == HTTPStatus.BAD_REQUEST
    assert "activate another" in payload["error"]


def test_get_models():
    s = FakeServer()
    call(s, "POST", ["", "provider", "models"], json.dumps({"model": "m2"}).encode())
    status, payload = call(s, "GET", ["", "provider", "models"])
    assert status == HTTPStatus.OK
    assert payload["active"] == "deepseek-chat"
    assert "m2" in payload["models"]

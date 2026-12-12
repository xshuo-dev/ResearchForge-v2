"""Tests for the OpenAI-compatible gateway endpoint."""
from __future__ import annotations

import json
from http import HTTPStatus

from runtime.sidecar import routes_gateway


class FakeServer:
    def __init__(self) -> None:
        self.settings = {
            "llm.provider": "p",
            "llm.active_provider": "p",
            "llm.active_account": "a1",
            "llm.providers": json.dumps([{
                "id": "p", "name": "P", "baseUrl": "https://p", "protocol": "openai",
                "models": ["m1", "m2"], "selectedModels": ["m1"],
            }]),
            "llm.accounts": json.dumps([
                {"id": "a1", "providerId": "p", "label": "1", "keyPrefix": "sk-", "keySource": "x"},
            ]),
        }
        self.keys = {"a1": "key-one"}

    def _json(self, body: bytes) -> dict:
        return json.loads(body.decode("utf-8") or "{}")

    @property
    def store(self): return self

    @property
    def secrets(self): return self

    def get_setting(self, k, d=""): return self.settings.get(k, d)
    def set_setting(self, k, v): self.settings[k] = v
    def get(self, server, name): return self.keys.get(name)


def call(s, method, tail, body=b"{}"):
    return routes_gateway.handle(s, method, ["", "gateway"] + tail, {}, body)


def test_status():
    s = FakeServer()
    status, payload = call(s, "GET", ["status"])
    assert status == HTTPStatus.OK
    assert payload["status"] == "ok"
    assert payload["providers"] == 1 and payload["accounts"] == 1


def test_models_list():
    s = FakeServer()
    status, payload = call(s, "GET", ["models"])
    assert status == HTTPStatus.OK
    assert payload["object"] == "list"
    ids = [m["id"] for m in payload["data"]]
    assert ids == ["m1"]  # only selected models from active provider


def test_chat_completions_no_messages():
    s = FakeServer()
    status, payload = call(s, "POST", ["chat", "completions"], b"{}")
    assert status == HTTPStatus.BAD_REQUEST
    assert "messages" in payload["error"]["message"]


def test_chat_completions_success(monkeypatch):
    s = FakeServer()

    class FakeResponse:
        def model_dump(self): return {"id": "chatcmpl-1", "object": "chat.completion", "choices": []}

    captured = {}
    def fake_call(self, config, messages, **kwargs):
        captured["messages"] = messages
        captured["model"] = config.model
        return FakeResponse()

    monkeypatch.setattr(routes_gateway.PooledCompletion, "__call__", fake_call)
    status, payload = call(s, "POST", ["chat", "completions"], json.dumps({
        "model": "m1", "messages": [{"role": "user", "content": "hi"}],
    }).encode())
    assert status == HTTPStatus.OK
    assert payload["id"] == "chatcmpl-1"
    assert captured["model"] == "m1"

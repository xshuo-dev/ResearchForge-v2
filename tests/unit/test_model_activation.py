"""Tests for model activation endpoint in the provider registry."""
from __future__ import annotations

import json
from http import HTTPStatus
from tests.unit.test_provider_registry_routes import FakeServer, call


def test_activate_model_route():
    s = FakeServer()
    call(s, "POST", ["", "providers"], json.dumps({
        "name": "P", "baseUrl": "https://p", "protocol": "openai", "models": ["m1", "m2"],
    }).encode())
    status, payload = call(s, "POST", ["", "providers", "p", "models", "activate"], json.dumps({
        "model": "m2",
    }).encode())
    assert status == HTTPStatus.OK
    assert payload["activeModel"] == "m2"
    assert s.store.get_setting("llm.model") == "m2"
    assert s.store.get_setting("llm.active_provider") == "p"


def test_activate_unselected_model_rejected():
    s = FakeServer()
    call(s, "POST", ["", "providers"], json.dumps({
        "name": "P", "baseUrl": "https://p", "protocol": "openai", "models": ["m1"],
    }).encode())
    status, _ = call(s, "POST", ["", "providers", "p", "models", "activate"], json.dumps({
        "model": "m999",
    }).encode())
    assert status == HTTPStatus.BAD_REQUEST


def test_activate_missing_model_rejected():
    s = FakeServer()
    call(s, "POST", ["", "providers"], json.dumps({
        "name": "P", "baseUrl": "https://p", "protocol": "openai", "models": ["m1"],
    }).encode())
    status, _ = call(s, "POST", ["", "providers", "p", "models", "activate"], b"{}")
    assert status == HTTPStatus.BAD_REQUEST

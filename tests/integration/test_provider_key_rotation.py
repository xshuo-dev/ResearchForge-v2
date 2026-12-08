"""Key rotation: the sidecar owns when a key was last written, the UI only reads it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "state"
    projects = scratch / "projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    store = Store(state / "rf.db")
    store.migrate()
    yield Sidecar(state, store, "rotation-token", projects)
    store.close()


def _post(server: Sidecar, path: str, payload: dict):
    return server.handle("POST", "/v1" + path, json.dumps(payload).encode("utf-8"))


def _get(server: Sidecar, path: str):
    return server.handle("GET", "/v1" + path, b"")


def test_no_rotation_is_recorded_before_a_key_is_written(sidecar: Sidecar, monkeypatch):
    # A developer machine may already export DEEPSEEK_API_KEY; rotation is about what
    # this workspace stored, so only the timestamp is asserted here.
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    status, payload = _get(sidecar, "/provider")
    assert status == 200, payload
    assert payload["provider"]["keyRotatedAt"] == ""


def test_writing_a_key_stamps_the_rotation_time(sidecar: Sidecar):
    status, payload = _post(
        sidecar,
        "/provider",
        {
            "provider": "deepseek",
            "baseUrl": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "apiKey": "sk-rotate-abcdefghijkl",
        },
    )
    assert status == 200, payload
    stamped = payload["provider"]["keyRotatedAt"]
    assert stamped, payload
    assert sidecar.store.get_setting("llm.key_rotated_at") == stamped

    # A later GET reports the same fact, and the key itself never travels with it.
    status, again = _get(sidecar, "/provider")
    assert status == 200
    assert again["provider"]["keyRotatedAt"] == stamped
    assert "abcdefghijkl" not in json.dumps(again)


def test_rotating_only_the_key_keeps_provider_and_model(sidecar: Sidecar):
    _post(
        sidecar,
        "/provider",
        {
            "provider": "openai",
            "baseUrl": "https://api.openai.com/v1",
            "model": "gpt-4o-mini",
            "apiKey": "sk-first-aaaaaaaaaaaa",
        },
    )
    status, payload = _post(
        sidecar,
        "/provider",
        {
            "provider": "openai",
            "baseUrl": "https://api.openai.com/v1",
            "model": "gpt-4o-mini",
            "apiKey": "sk-second-bbbbbbbbbbbb",
        },
    )
    assert status == 200, payload
    assert payload["provider"]["keyPrefix"] == "sk-..."
    assert sidecar.store.get_setting("llm.provider") == "openai"
    assert sidecar.store.get_setting("llm.model") == "gpt-4o-mini"
    assert sidecar.secrets.get("llm", "api_key") == "sk-second-bbbbbbbbbbbb"


def test_import_env_also_stamps_a_rotation(sidecar: Sidecar, monkeypatch):
    monkeypatch.setenv("RF_LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-imported-cccccccccc")

    status, payload = _post(sidecar, "/provider/import-env", {})
    assert status == 200, payload
    assert payload["provider"]["keyRotatedAt"]
    assert sidecar.store.get_setting("llm.key_rotated_at")

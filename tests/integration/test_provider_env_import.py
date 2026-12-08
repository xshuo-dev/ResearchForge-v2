"""RC provider import: RF_LLM_* environment block -> stored provider config."""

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
    yield Sidecar(state, store, "provider-import-token", projects)


def _call(server: Sidecar, path: str):
    return server.handle("POST", "/v1" + path, b"")


def test_import_env_refuses_when_environment_is_empty(sidecar: Sidecar, monkeypatch):
    for name in ("RF_LLM_PROVIDER", "RF_LLM_BASE_URL", "RF_LLM_MODEL", "RF_LLM_KEY_ENV", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    status, payload = _call(sidecar, "/provider/import-env")
    assert status == 400, payload
    assert "no RF_LLM_PROVIDER" in payload["error"]


def test_import_env_copies_fields_and_masks_the_key(sidecar: Sidecar, monkeypatch):
    monkeypatch.setenv("RF_LLM_PROVIDER", "openai")
    monkeypatch.setenv("RF_LLM_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("RF_LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-abcdefghijklmnop")

    status, payload = _call(sidecar, "/provider/import-env")
    assert status == 200, payload

    imported = payload["imported"]
    assert imported["provider"] == "openai"
    assert imported["baseUrl"] == "https://api.openai.com/v1"
    assert imported["model"] == "gpt-4o-mini"
    assert imported["keyStored"] is True

    described = payload["provider"]
    assert described["keyPresent"] is True
    # The key itself must never come back, only a 3-char prefix.
    body = json.dumps(payload)
    assert "abcdefghijklmnop" not in body
    assert described["keyPrefix"].endswith("...")

    # Settings were persisted, and the key landed in the secure store.
    assert sidecar.store.get_setting("llm.provider") == "openai"
    assert sidecar.store.get_setting("llm.model") == "gpt-4o-mini"
    assert sidecar.secrets.get("llm", "api_key") == "sk-test-abcdefghijklmnop"

    sidecar.store.close()

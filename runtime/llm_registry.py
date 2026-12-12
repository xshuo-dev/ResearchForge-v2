"""Multi-provider / multi-account registry for the model gateway.

Design notes
------------
* All metadata lives in the store as JSON settings; API keys never do — they
  live in the DPAPI-protected SecretStore under server_id ``llm-account``.
* Backward compatible: when no provider registry exists, the legacy single
  ``llm.provider`` / ``llm.base_url`` / ``llm.model`` config is synthesised as
  one provider with one account so older installs keep working.
* Nothing here logs a secret: only key prefixes are ever returned to callers.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

PROVIDERS_KEY = "llm.providers"
ACCOUNTS_KEY = "llm.accounts"
ACTIVE_PROVIDER_KEY = "llm.active_provider"
ACTIVE_ACCOUNT_KEY = "llm.active_account"

PROTOCOLS = ("openai", "responses", "anthropic", "gemini", "system-one")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


class RegistryError(ValueError):
    """A provider/account mutation that cannot be satisfied."""


def _slug(value: str) -> str:
    slug = _SLUG_RE.sub("-", str(value).strip().lower()).strip("-")
    return slug or "provider"


def _load(store: Any, key: str) -> list[dict[str, Any]]:
    try:
        raw = str(store.get_setting(key, "") or "").strip()
        data = json.loads(raw) if raw else []
    except (ValueError, TypeError):
        data = []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _save(store: Any, key: str, value: list[dict[str, Any]]) -> None:
    store.set_setting(key, json.dumps(value, ensure_ascii=False))


def _legacy_provider(store: Any, secrets: Any) -> tuple[list[dict], list[dict]]:
    """Synthesise a provider+account from the legacy single-model settings."""
    name = str(store.get_setting("llm.provider", "") or "deepseek").strip()
    base = str(store.get_setting("llm.base_url", "") or "https://api.deepseek.com").strip().rstrip("/")
    model = str(store.get_setting("llm.model", "") or "deepseek-flash").strip()
    key_env = str(store.get_setting("llm.key_env", "") or "DEEPSEEK_API_KEY").strip()
    pid = _slug(name)
    secret = secrets.get("llm", "api_key") if secrets else None
    if not secret:
        import os
        secret = os.environ.get(key_env, "").strip()
    account = {
        "id": "legacy", "providerId": pid, "label": key_env,
        "keyPrefix": (secret[:3] + "...") if secret else "",
        "keySource": "secure store" if secrets and secrets.get("llm", "api_key") else "env/unset",
    }
    provider = {
        "id": pid, "name": name, "baseUrl": base,
        "protocol": "openai", "models": [model] if model else [],
        "selectedModels": [model] if model else [],
    }
    return [provider], [account]


def providers(store: Any, secrets: Any) -> list[dict[str, Any]]:
    data = _load(store, PROVIDERS_KEY)
    if data:
        return data
    legacy, _ = _legacy_provider(store, secrets)
    return legacy


def accounts(store: Any, secrets: Any) -> list[dict[str, Any]]:
    data = _load(store, ACCOUNTS_KEY)
    if data:
        return data
    _, legacy = _legacy_provider(store, secrets)
    return legacy


def active_ids(store: Any) -> tuple[str, str]:
    return (
        str(store.get_setting(ACTIVE_PROVIDER_KEY, "") or ""),
        str(store.get_setting(ACTIVE_ACCOUNT_KEY, "") or ""),
    )


def add_provider(store: Any, name: str, base_url: str, protocol: str, models: list[str] | None = None) -> dict:
    name = str(name).strip()
    if not name:
        raise RegistryError("provider name is required")
    if protocol not in PROTOCOLS:
        raise RegistryError(f"unsupported protocol: {protocol}")
    base_url = str(base_url).strip().rstrip("/")
    data = providers(store, None)
    pid = _slug(name)
    if any(p.get("id") == pid for p in data):
        raise RegistryError(f"provider {name!r} already exists")
    provider = {
        "id": pid, "name": name, "baseUrl": base_url, "protocol": protocol,
        "models": [], "selectedModels": [],
    }
    for m in models or []:
        model = str(m).strip()
        if model and model not in provider["models"]:
            provider["models"].append(model)
            provider["selectedModels"].append(model)
    data.append(provider)
    _save(store, PROVIDERS_KEY, data)
    if not store.get_setting(ACTIVE_PROVIDER_KEY, ""):
        store.set_setting(ACTIVE_PROVIDER_KEY, pid)
    return provider


def remove_provider(store: Any, secrets: Any, provider_id: str) -> None:
    data = [p for p in providers(store, secrets) if p.get("id") != provider_id]
    _save(store, PROVIDERS_KEY, data)
    accs = [a for a in accounts(store, secrets) if a.get("providerId") != provider_id]
    _save(store, ACCOUNTS_KEY, accs)
    if store.get_setting(ACTIVE_PROVIDER_KEY, "") == provider_id:
        store.set_setting(ACTIVE_PROVIDER_KEY, data[0]["id"] if data else "")


def add_account(store: Any, secrets: Any, provider_id: str, label: str, api_key: str) -> dict:
    if not any(p.get("id") == provider_id for p in providers(store, secrets)):
        raise RegistryError(f"unknown provider: {provider_id}")
    label = str(label).strip() or "API key"
    api_key = str(api_key).strip()
    if not api_key:
        raise RegistryError("api key is required")
    accs = accounts(store, secrets)
    aid = f"{provider_id}-{len(accs) + 1}"
    while any(a.get("id") == aid for a in accs):
        aid = f"{provider_id}-{int(aid.rsplit('-', 1)[1]) + 1}"
    secrets.put("llm-account", aid, api_key)
    acc = {
        "id": aid, "providerId": provider_id, "label": label,
        "keyPrefix": api_key[:3] + "...", "keySource": "secure store",
    }
    accs.append(acc)
    _save(store, ACCOUNTS_KEY, accs)
    if not store.get_setting(ACTIVE_ACCOUNT_KEY, ""):
        store.set_setting(ACTIVE_ACCOUNT_KEY, aid)
    return acc


def remove_account(store: Any, secrets: Any, account_id: str) -> None:
    accs = [a for a in accounts(store, secrets) if a.get("id") != account_id]
    _save(store, ACCOUNTS_KEY, accs)
    secrets.forget("llm-account", account_id)
    if store.get_setting(ACTIVE_ACCOUNT_KEY, "") == account_id:
        store.set_setting(ACTIVE_ACCOUNT_KEY, accs[0]["id"] if accs else "")

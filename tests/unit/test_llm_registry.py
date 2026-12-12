"""Tests for the Magpie-style multi-provider/account registry."""
from __future__ import annotations

import json

import pytest

from runtime import llm_registry as reg


class FakeStore:
    def __init__(self) -> None:
        self.settings: dict[str, str] = {
            "llm.provider": "deepseek",
            "llm.base_url": "https://api.deepseek.com",
            "llm.model": "deepseek-flash",
        }

    def set_setting(self, key: str, value: str) -> None:
        self.settings[key] = value

    def get_setting(self, key: str, default: str = "") -> str:
        return self.settings.get(key, default)

    def audit(self, action: str, detail: dict) -> None:
        pass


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


class TestLegacyMigration:
    def test_legacy_becomes_provider_and_account(self):
        s = FakeStore()
        ps = reg.providers(s, None)
        accs = reg.accounts(s, None)
        assert len(ps) == 1 and ps[0]["id"] == "deepseek"
        assert len(accs) == 1 and accs[0]["id"] == "legacy"

    def test_active_ids_default_empty(self):
        assert reg.active_ids(FakeStore()) == ("", "")


class TestProviders:
    def test_add_provider(self):
        s = FakeStore()
        p = reg.add_provider(s, "My Relay", "https://my.api/v1/", "openai", ["m1", "m2"])
        assert p["id"] == "my-relay"
        assert p["baseUrl"] == "https://my.api/v1"
        assert p["models"] == ["m1", "m2"]
        assert p["selectedModels"] == ["m1", "m2"]
        assert reg.active_ids(s)[0] == "my-relay"  # first becomes active

    def test_duplicate_provider_rejected(self):
        s = FakeStore()
        reg.add_provider(s, "My Relay", "https://x", "openai")
        with pytest.raises(reg.RegistryError, match="already exists"):
            reg.add_provider(s, "My Relay", "https://y", "openai")

    def test_unsupported_protocol_rejected(self):
        with pytest.raises(reg.RegistryError, match="unsupported protocol"):
            reg.add_provider(FakeStore(), "X", "https://x", "bogus")

    def test_remove_provider(self):
        s = FakeStore(); sec = FakeSecrets()
        reg.add_provider(s, "Temp", "https://t", "openai")
        reg.remove_provider(s, sec, "temp")
        assert all(p["id"] != "temp" for p in reg.providers(s, sec))


class TestAccounts:
    def test_add_account_stores_secret(self):
        s = FakeStore(); sec = FakeSecrets()
        reg.add_provider(s, "P", "https://p", "openai")
        acc = reg.add_account(s, sec, "p", "key-1", "sk-abcdefgh")
        assert acc["keyPrefix"] == "sk-..."
        assert acc["keySource"] == "secure store"
        assert sec.get("llm-account", acc["id"]) == "sk-abcdefgh"
        assert reg.active_ids(s)[1] == acc["id"]

    def test_unknown_provider_rejected(self):
        with pytest.raises(reg.RegistryError, match="unknown provider"):
            reg.add_account(FakeStore(), FakeSecrets(), "ghost", "x", "sk-12345678")

    def test_empty_key_rejected(self):
        s = FakeStore(); sec = FakeSecrets()
        reg.add_provider(s, "P", "https://p", "openai")
        with pytest.raises(reg.RegistryError, match="api key is required"):
            reg.add_account(s, sec, "p", "x", "")

    def test_remove_account_forgets_secret(self):
        s = FakeStore(); sec = FakeSecrets()
        reg.add_provider(s, "P", "https://p", "openai")
        acc = reg.add_account(s, sec, "p", "x", "sk-12345678")
        reg.remove_account(s, sec, acc["id"])
        assert sec.get("llm-account", acc["id"]) is None
        assert acc["id"] not in [a["id"] for a in reg.accounts(s, sec)]

    def test_multiple_accounts_same_provider(self):
        s = FakeStore(); sec = FakeSecrets()
        reg.add_provider(s, "P", "https://p", "openai")
        a1 = reg.add_account(s, sec, "p", "a", "sk-11111111")
        a2 = reg.add_account(s, sec, "p", "b", "sk-22222222")
        assert a1["id"] != a2["id"]
        assert len([a for a in reg.accounts(s, sec) if a["providerId"] == "p"]) == 2

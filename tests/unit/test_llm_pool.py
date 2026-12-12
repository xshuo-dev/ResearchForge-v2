"""Tests for Magpie-style runtime account failover."""
from __future__ import annotations

import pytest

from runtime.llm_pool import AccountCooldown, PooledCompletion, is_rate_limit


class FakeStore:
    def __init__(self) -> None:
        self.settings = {"llm.provider": "p", "llm.active_provider": "p"}
        self.audits = []

    def set_setting(self, k, v): self.settings[k] = v
    def get_setting(self, k, d=""): return self.settings.get(k, d)
    def audit(self, a, d): pass


class FakeSecrets:
    def __init__(self, keys): self.keys = keys
    def get(self, server, name): return self.keys.get(name)


class RateLimitError(Exception):
    pass


class TestRateLimitDetection:
    @pytest.mark.parametrize("msg", [
        "HTTP 429 Too Many Requests", "rate limit exceeded", "RATELIMIT",
        "quota exhausted", "insufficient balance", "insufficient_balance_error",
        "model overloaded", "Too many requests",
    ])
    def test_detected(self, msg):
        assert is_rate_limit(RateLimitError(msg))

    def test_other_error_not_detected(self):
        assert not is_rate_limit(ValueError("invalid api key"))


class TestCooldown:
    def test_mark_and_check(self):
        cd = AccountCooldown()
        assert not cd.is_cooling("a")
        cd.mark("a", "429")
        assert cd.is_cooling("a")
        assert cd.reason("a") == "429"
        cd.clear("a")
        assert not cd.is_cooling("a")


class TestFailover:
    def _setup(self, monkeypatch):
        store = FakeStore()
        reg_data = {
            "llm.providers": '[{"id":"p","name":"P","baseUrl":"https://p","protocol":"openai","models":["m1"],"selectedModels":["m1"]}]',
            "llm.accounts": '[{"id":"a1","providerId":"p","label":"1","keyPrefix":"sk-","keySource":"x"},{"id":"a2","providerId":"p","label":"2","keyPrefix":"sk-","keySource":"x"}]',
            "llm.active_account": "a1",
        }
        store.settings.update(reg_data)
        secrets = FakeSecrets({"a1": "key-one", "a2": "key-two"})
        return store, secrets

    def test_fails_over_on_429(self, monkeypatch):
        store, secrets = self._setup(monkeypatch)
        calls = []

        def fake_complete(**kwargs):
            calls.append(kwargs["api_key"])
            if kwargs["api_key"] == "key-one":
                raise RateLimitError("429 rate limit")
            return "OK"

        pool = PooledCompletion(store, secrets, complete=fake_complete)
        config = type("C", (), {"name": "p", "base_url": "https://p", "model": "m1",
                                "key_env": "K", "require_key": lambda self: "x"})()
        result = pool(config, [{"role": "user", "content": "hi"}])
        assert result == "OK"
        assert calls == ["key-one", "key-two"]
        assert len(pool.events) == 1
        assert pool.events[0].account_id == "a1"

    def test_no_failover_on_other_error(self, monkeypatch):
        store, secrets = self._setup(monkeypatch)
        calls = []

        def fake_complete(**kwargs):
            calls.append(kwargs["api_key"])
            raise ValueError("bad key")

        pool = PooledCompletion(store, secrets, complete=fake_complete)
        config = type("C", (), {"name": "p", "base_url": "https://p", "model": "m1",
                                "key_env": "K", "require_key": lambda self: "x"})()
        with pytest.raises(ValueError, match="bad key"):
            pool(config, [{"role": "user", "content": "hi"}])
        assert calls == ["key-one"]  # no failover on non-rate-limit errors

    def test_all_exhausted_raises(self, monkeypatch):
        store, secrets = self._setup(monkeypatch)

        def fake_complete(**kwargs):
            raise RateLimitError("quota exhausted")

        pool = PooledCompletion(store, secrets, complete=fake_complete)
        config = type("C", (), {"name": "p", "base_url": "https://p", "model": "m1",
                                "key_env": "K", "require_key": lambda self: "x"})()
        with pytest.raises(RuntimeError, match="all 2 pooled accounts"):
            pool(config, [{"role": "user", "content": "hi"}])

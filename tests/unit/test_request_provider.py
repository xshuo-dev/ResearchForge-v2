"""Request-scoped provider override: concurrent agents never clobber each other."""

from __future__ import annotations

import pytest

from runtime.harness.request_provider import resolve_request_provider
from runtime.llm_provider import ProviderConfig


@pytest.fixture()
def base_factory():
    config = ProviderConfig(
        name="deepseek",
        base_url="https://api.deepseek.com",
        model="deepseek-flash",
        key_env="DEEPSEEK_API_KEY",
        api_key="sk-global-key",
        key_source="global",
    )
    return lambda: config


def test_blank_override_returns_global_untouched(base_factory):
    config = resolve_request_provider(base_factory, None)
    assert config.name == "deepseek"
    assert config.api_key == "sk-global-key"
    assert config.key_source == "global"

    config = resolve_request_provider(base_factory, {"provider": "  ", "model": ""})
    assert config.name == "deepseek"
    assert config.api_key == "sk-global-key"


def test_model_only_override_keeps_global_key(base_factory):
    config = resolve_request_provider(base_factory, {"model": "deepseek-reasoner"})
    assert config.model == "deepseek-reasoner"
    assert config.name == "deepseek"
    assert config.base_url == "https://api.deepseek.com"
    assert config.api_key == "sk-global-key"
    assert config.key_source == "request override"


def test_full_override_switches_provider(base_factory):
    config = resolve_request_provider(
        base_factory,
        {"provider": "openai", "baseUrl": "https://api.openai.com/v1", "model": "gpt-4o-mini", "apiKey": "sk-openai"},
    )
    assert config.name == "openai"
    assert config.base_url == "https://api.openai.com/v1"
    assert config.model == "gpt-4o-mini"
    assert config.api_key == "sk-openai"


def test_concurrent_overrides_do_not_leak(base_factory):
    """Two simulated concurrent requests each get their own provider."""
    a = resolve_request_provider(base_factory, {"provider": "openai", "model": "gpt-4o-mini", "apiKey": "sk-a"})
    b = resolve_request_provider(base_factory, {"provider": "glm", "model": "glm-4-flash", "apiKey": "sk-b"})
    assert a.name == "openai" and a.api_key == "sk-a"
    assert b.name == "glm" and b.api_key == "sk-b"
    # The global factory is untouched.
    assert base_factory().name == "deepseek"


def test_stored_config_is_never_mutated(base_factory):
    before = vars(base_factory())
    resolve_request_provider(base_factory, {"provider": "openai", "model": "gpt-4o-mini", "apiKey": "sk-x"})
    after = vars(base_factory())
    assert before == after

"""Provider resolution must be testable without any network or real key."""

from __future__ import annotations

import pathlib

import pytest

from runtime import llm_provider
from runtime.llm_provider import ProviderError, litellm_model, resolve_provider


@pytest.fixture()
def no_credentials(monkeypatch):
    """Point the fallback at a path that does not exist (tmpdir plugin is off)."""
    monkeypatch.setattr(llm_provider, "CREDENTIALS_PATH", pathlib.Path("__no_such_credentials__.yaml__"))
    return None


def test_defaults_target_the_deepseek_official_api(no_credentials):
    config = resolve_provider({})
    assert config.base_url == "https://api.deepseek.com"
    assert config.model == "deepseek-flash"
    assert config.key_env == "DEEPSEEK_API_KEY"
    assert config.api_key == ""
    assert config.key_source == "unset"


def test_environment_key_is_used_and_masked(no_credentials):
    config = resolve_provider({"DEEPSEEK_API_KEY": "sk-test-0123456789abcdef"})
    assert config.api_key == "sk-test-0123456789abcdef"
    assert config.key_source == "process env"
    described = config.describe()
    assert described["keyPresent"] is True
    assert described["keyLength"] == len("sk-test-0123456789abcdef")
    assert "0123456789abcdef" not in str(described)
    assert described["keyPrefix"] == "sk-..."


def test_explicit_overrides_win():
    config = resolve_provider(
        {
            "RF_LLM_PROVIDER": "custom",
            "RF_LLM_BASE_URL": "https://example.invalid/v1/",
            "RF_LLM_MODEL": "some-model",
            "RF_LLM_KEY_ENV": "OTHER_KEY",
            "OTHER_KEY": "abc",
            "DEEPSEEK_API_KEY": "ignored",
        }
    )
    assert config.name == "custom"
    assert config.base_url == "https://example.invalid/v1"
    assert config.model == "some-model"
    assert config.api_key == "abc"


def test_credentials_file_is_only_a_fallback(scratch, monkeypatch):
    secrets = scratch / ".credentials.yaml"
    secrets.write_text('refs:\n  DEEPSEEK_API_KEY: sk-from-file\n', encoding="utf-8")
    monkeypatch.setattr(llm_provider, "CREDENTIALS_PATH", pathlib.Path(secrets))

    fallback = resolve_provider({})
    assert fallback.api_key == "sk-from-file"
    assert fallback.key_source == "dsh credentials ref"

    prefer_env = resolve_provider({"DEEPSEEK_API_KEY": "sk-from-env"})
    assert prefer_env.api_key == "sk-from-env"
    assert prefer_env.key_source == "process env"


def test_missing_key_refuses_to_start_a_real_turn(no_credentials):
    config = resolve_provider({})
    with pytest.raises(ProviderError):
        config.require_key()


def test_litellm_prefix_is_added_only_once(no_credentials):
    assert litellm_model(resolve_provider({})) == "openai/deepseek-flash"
    assert litellm_model(resolve_provider({"RF_LLM_MODEL": "openai/deepseek-chat"})) == "openai/deepseek-chat"

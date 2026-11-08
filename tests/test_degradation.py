"""P7-15: when a dependency is missing, say so and stop. Never invent the result."""

from __future__ import annotations

import pytest

from runtime import llm_provider
from runtime.research.gpu import GpuError, choose_device, probe_gpu
from runtime.research.skills import SkillError, group_statistics
from runtime.thesis import literature as lit


def test_a_missing_model_key_says_which_variable_to_set(monkeypatch):
    monkeypatch.delenv(llm_provider.DEEPSEEK_KEY_ENV, raising=False)
    monkeypatch.setattr(llm_provider, "_from_credentials_file", lambda _name: "")
    config = llm_provider.resolve_provider()
    assert config.api_key == ""
    assert config.key_source == "unset"
    with pytest.raises(llm_provider.ProviderError) as caught:
        config.require_key()
    assert llm_provider.DEEPSEEK_KEY_ENV in str(caught.value)


def test_a_blank_model_key_is_not_accepted(monkeypatch):
    monkeypatch.setenv(llm_provider.DEEPSEEK_KEY_ENV, "   ")
    monkeypatch.setattr(llm_provider, "_from_credentials_file", lambda _name: "")
    with pytest.raises(llm_provider.ProviderError):
        llm_provider.resolve_provider().require_key()


def test_the_provider_descriptor_never_carries_the_key(monkeypatch):
    monkeypatch.setenv(llm_provider.DEEPSEEK_KEY_ENV, "sk-abcdef0123456789")
    described = llm_provider.resolve_provider().describe()
    assert described["keyPresent"] is True
    assert described["keyLength"] == 19
    assert "sk-abcdef0123456789" not in str(described)


def test_a_missing_gpu_is_a_reason_not_a_zero():
    profile = probe_gpu()
    decision = choose_device(profile, want_gpu=False)
    assert decision["device"] == "cpu"
    assert decision["reason"] == "cpu was requested"
    if profile.usable:
        pytest.skip("this host has a usable torch build; the degraded branch needs one without it")
    assert profile.describe()["reason"]
    with pytest.raises(GpuError):
        choose_device(profile, want_gpu=True)


def test_statistics_on_a_dataset_too_small_to_be_meaningful_are_refused():
    rows = [{"group": "control", "y": 1.0}, {"group": "treatment", "y": 2.0}]
    with pytest.raises(SkillError):
        group_statistics(rows, group="group", value="y")


def test_an_unreachable_literature_api_reports_the_failure_not_an_empty_result():
    def refuse(*_args, **_kwargs):
        raise OSError("the network is down")

    provider = lit.Crossref(transport=refuse, timeout=2.0)
    with pytest.raises(lit.LiteratureError) as caught:
        provider.search("attention", limit=3)
    assert "network" in str(caught.value).lower() or "refused" in str(caught.value).lower()


def test_a_hanging_literature_api_times_out():
    def hang(*_args, **_kwargs):
        raise OSError("timed out")

    provider = lit.Crossref(transport=hang, timeout=0.05)
    with pytest.raises(lit.LiteratureError):
        provider.search("attention", limit=3)

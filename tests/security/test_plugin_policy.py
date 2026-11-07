"""P2-19: plugin policy - default deny, digest identity, explicit risk notes."""

from __future__ import annotations

import pytest

from runtime.extensions.model import Extension, ExtensionError, Kind
from runtime.extensions.plugins import PluginPolicy, PluginPolicyError
from runtime.sidecar.store import Store

DIGEST = "a" * 64
OTHER = "b" * 64


@pytest.fixture()
def store(scratch):
    keeper = Store(scratch / "rf.db")
    try:
        yield keeper
    finally:
        keeper.close()


def _plugin(extension_hash: str = DIGEST, licence: str = "MIT") -> Extension:
    plugin = Extension(
        id="plugin.sample",
        kind=Kind.PLUGIN,
        name="Sample plugin",
        version="1.0.0",
        hash=extension_hash,
        source="local",
        licence=licence,
        permissions=[extension_hash],
    )
    plugin.enable()
    return plugin


def test_default_is_deny(store):
    policy = PluginPolicy.load(store)
    assert policy.describe()["default"] == "deny"
    with pytest.raises(PluginPolicyError) as error:
        policy.check(_plugin())
    assert "denied by default" in str(error.value)


def test_allow_listed_digest_can_load(store):
    policy = PluginPolicy.load(store)
    policy.allow(DIGEST, "reviewed by hand on 2026-11-07")
    policy.save(store)

    reloaded = PluginPolicy.load(store)
    reloaded.check(_plugin())  # does not raise
    assert reloaded.describe()["allowed"] == [DIGEST]
    assert "reviewed by hand" in reloaded.describe()["notes"][DIGEST]


def test_a_different_build_of_the_same_plugin_is_denied(store):
    policy = PluginPolicy.load(store)
    policy.allow(DIGEST, "")
    with pytest.raises(PluginPolicyError):
        policy.check(_plugin(extension_hash=OTHER))


def test_disabled_plugin_is_denied_even_when_allow_listed(store):
    policy = PluginPolicy.load(store)
    policy.allow(DIGEST, "")
    plugin = _plugin()
    plugin.disable()
    with pytest.raises(PluginPolicyError) as error:
        policy.check(plugin)
    assert "not enabled" in str(error.value)


def test_plugin_without_a_licence_is_denied(store):
    policy = PluginPolicy.load(store)
    policy.allow(DIGEST, "")
    with pytest.raises(PluginPolicyError) as error:
        policy.check(_plugin(licence=""))
    assert "licence" in str(error.value)


def test_policy_only_applies_to_plugins(store):
    policy = PluginPolicy.load(store)
    policy.allow(DIGEST, "")
    skill = Extension(
        id="skill.sample",
        kind=Kind.SKILL,
        name="Sample skill",
        version="1.0.0",
        hash=DIGEST,
        source="local",
        licence="MIT",
    )
    with pytest.raises(PluginPolicyError):
        policy.check(skill)


def test_revoke_removes_the_grant(store):
    policy = PluginPolicy.load(store)
    policy.allow(DIGEST, "note")
    assert policy.revoke(DIGEST) is True
    assert policy.revoke(DIGEST) is False
    with pytest.raises(PluginPolicyError):
        policy.check(_plugin())


@pytest.mark.parametrize("digest", ["", "xyz", "a" * 63, "A" * 64 + "x", "../" + "a" * 61])
def test_bad_digests_are_refused(digest):
    policy = PluginPolicy()
    with pytest.raises(PluginPolicyError):
        policy.allow(digest)


def test_corrupt_policy_falls_back_to_deny(store):
    store.set_setting("plugins.policy", "{broken")
    policy = PluginPolicy.load(store)
    assert policy.allowed == set()
    with pytest.raises(PluginPolicyError):
        policy.check(_plugin())


def test_plugin_hash_must_be_a_digest(store):
    with pytest.raises(ExtensionError):
        _plugin(extension_hash="not-a-digest")

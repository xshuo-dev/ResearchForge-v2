"""P7-06: the build refuses third-party code it cannot contain, and says why."""

from __future__ import annotations

import pytest

from runtime.security.sandbox_policy import (
    CodeDecision,
    Isolation,
    SandboxError,
    decide,
    describe_policy,
    detect_isolation,
    isolation_for,
)


def test_the_detected_isolation_is_not_dressed_up_as_a_sandbox():
    """Directory confinement is real, but it is not containment and must not be called so."""

    current = detect_isolation()
    assert current.level == "directory"
    assert current.directory_confinement is True
    assert current.kill_tree is True
    assert current.contained is False
    assert current.network_blocked is False
    assert "no AppContainer" in current.reason or "no OS-level sandbox" in current.reason


def test_third_party_code_is_disabled_without_a_sandbox():
    for kind in ("skill-script", "mcp-server", "plugin-binary"):
        decision = decide(kind)
        assert decision.allowed is False, kind
        assert decision.required_level == "restricted_token"
        assert "stays disabled" in decision.reason
        assert decision.isolation["level"] == "directory"


def test_the_users_own_code_still_runs():
    for kind in ("workspace-script", "first-party-tool"):
        decision = decide(kind)
        assert decision.allowed is True
        assert decision.required_level == "none"


def test_a_stronger_isolation_flips_the_decision():
    sandboxed = Isolation(
        level="restricted_token",
        reason="test double: an AppContainer token was applied",
        directory_confinement=True,
        kill_tree=True,
        network_blocked=True,
        filesystem_readonly_outside=True,
    )
    for kind in ("skill-script", "mcp-server", "plugin-binary"):
        decision = decide(kind, isolation=sandboxed)
        assert decision.allowed is True
        assert decision.isolation["contained"] is True


def test_unknown_code_kinds_are_an_error_not_a_default_allow():
    with pytest.raises(SandboxError):
        isolation_for("kernel-module")
    with pytest.raises(SandboxError):
        decide("kernel-module")


def test_the_policy_description_is_serialisable_and_complete():
    described = describe_policy()
    assert described["containedFrom"] == "restricted_token"
    assert set(described["kinds"]) == {
        "workspace-script",
        "first-party-tool",
        "skill-script",
        "mcp-server",
        "plugin-binary",
    }
    assert all(isinstance(item, dict) for item in described["kinds"].values())
    assert described["isolation"]["contained"] is False
    assert isinstance(CodeDecision.__dataclass_fields__, dict)  # frozen dataclass contract

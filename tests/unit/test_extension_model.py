"""P2-01: install, enable, authorize and execute are four separate facts."""

from __future__ import annotations

import hashlib

import pytest

from runtime.extensions import (
    Extension,
    ExtensionError,
    GrantState,
    Kind,
    State,
    schema_hash,
    three_way_summary,
    validate_plugin_digest,
)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make(kind: Kind = Kind.SKILL, **overrides) -> Extension:
    base = dict(
        id="research.paper-reader",
        kind=kind,
        name="Paper reader",
        version="1.0.0",
        hash=digest("bytes"),
        source="builtin",
    )
    base.update(overrides)
    return Extension(**base)


def test_install_alone_grants_nothing() -> None:
    skill = make()
    assert skill.state is State.INSTALLED
    assert skill.can_run() is False
    skill.enable()
    assert skill.state is State.ENABLED
    assert skill.can_run() is True
    skill.disable()
    assert skill.can_run() is False


def test_client_metadata_is_validated() -> None:
    with pytest.raises(ExtensionError):
        make(id="Not An Id")
    with pytest.raises(ExtensionError):
        make(version="1.0")
    with pytest.raises(ExtensionError):
        make(hash="not-a-digest")
    with pytest.raises(ExtensionError):
        Extension(
            id="research.x",
            kind="executable",  # type: ignore[arg-type]
            name="x",
            version="1.0.0",
            hash=digest("y"),
            source="s",
        )


def test_enabling_a_plugin_does_not_authorize_its_binary() -> None:
    binary = digest("plugin-binary")
    plugin = make(kind=Kind.PLUGIN, id="vendor.exec", hash=binary)
    plugin.enable()
    # enabled, but the digest is not allow-listed, so it still may not run.
    assert plugin.state is State.ENABLED
    assert plugin.can_run() is False
    plugin.permissions = [binary]
    assert plugin.can_run() is True
    assert validate_plugin_digest(binary, [binary]) is True
    assert validate_plugin_digest(digest("other"), [binary]) is False


def test_mcp_tool_authorization_is_per_tool_and_pinned_to_the_schema() -> None:
    server = make(kind=Kind.MCP, id="mcp.crossref")
    server.enable()
    schema = {"name": "search", "input": {"query": "string"}}
    grant = server.request_tool("search", schema)
    assert grant.state is GrantState.REQUESTED
    assert server.may_call("search", schema) is False, "a request is not an approval"

    server.grant_tool("search", schema)
    assert server.may_call("search", schema) is True
    assert server.authorized_tools() == ["search"]

    drifted = {"name": "search", "input": {"query": "string", "limit": "number"}}
    assert server.may_call("search", drifted) is False, "a changed schema must be re-approved"
    assert schema_hash(drifted) != schema_hash(schema)

    server.revoke_tool("search")
    assert server.may_call("search", schema) is False
    assert server.authorized_tools() == []


def test_a_disabled_server_cannot_call_even_authorized_tools() -> None:
    server = make(kind=Kind.MCP, id="mcp.crossref")
    server.enable()
    schema = {"name": "search"}
    server.grant_tool("search", schema)
    assert server.may_call("search", schema) is True
    server.disable()
    assert server.may_call("search", schema) is False


def test_skills_cannot_carry_tool_grants() -> None:
    with pytest.raises(ExtensionError):
        make(kind=Kind.SKILL).request_tool("anything", {})


def test_quarantine_stops_execution_and_needs_reinstall() -> None:
    skill = make()
    skill.enable()
    skill.quarantine("signature mismatch")
    assert skill.state is State.QUARANTINED
    assert skill.can_run() is False
    assert "signature mismatch" in skill.notes
    with pytest.raises(ExtensionError):
        skill.enable()
    skill._move(State.INSTALLED)  # reinstall path after the hash is verified again


def test_removed_is_terminal() -> None:
    skill = make()
    skill.remove()
    assert skill.state is State.REMOVED
    with pytest.raises(ExtensionError):
        skill.enable()


def test_describe_is_json_ready_and_never_claims_authority() -> None:
    server = make(kind=Kind.MCP, id="mcp.crossref")
    server.enable()
    server.request_tool("search", {"name": "search"})
    described = server.describe()
    assert described["kind"] == "mcp"
    assert described["canRun"] is True
    assert described["tools"][0]["state"] == "requested"
    assert described["tools"][0]["schemaHash"] == schema_hash({"name": "search"})


def test_three_way_summary_keeps_the_kinds_apart() -> None:
    items = [make(), make(kind=Kind.MCP, id="mcp.crossref"), make(kind=Kind.PLUGIN, id="vendor.exec")]
    assert three_way_summary(items) == {"skill": 1, "mcp": 1, "plugin": 1}

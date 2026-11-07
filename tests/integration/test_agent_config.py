"""P2-15: resolving prompt/model/skills/tool grants into one honest configuration.

The skills used here are the real built-in skill installed from the real archive, and the
MCP server is the real stdio process; nothing is stubbed except the model, which this test
never calls.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from runtime.extensions.installer import SkillInstaller
from runtime.extensions.registry import ExtensionRegistry
from runtime.harness.agent_config import (
    ConfigError,
    DEFAULT_PROMPT,
    load_profile,
    resolve_agent_config,
    save_profile,
)
from runtime.mcp.manager import McpManager, ServerSpec
from runtime.security.secrets import SecretStore
from runtime.sidecar.store import Store

REPO = Path(__file__).resolve().parents[2]
SKILL_ARCHIVE = REPO / "runtime" / "skills" / "dist" / "literature-review.zip"


@pytest.fixture()
def store(scratch):
    keeper = Store(scratch / "rf.db")
    try:
        yield keeper
    finally:
        keeper.close()


@pytest.fixture()
def registry(store, scratch):
    return ExtensionRegistry(
        store=store,
        installer=SkillInstaller(scratch / "skills", scratch / "staging"),
    )


def test_defaults_are_used_when_nothing_is_saved(store):
    resolved = resolve_agent_config(store)
    assert resolved.prompt == DEFAULT_PROMPT
    assert resolved.approval_mode == "auto"
    assert resolved.max_iterations == 8
    assert resolved.skills == []
    assert resolved.sources["prompt"] == "profile"


def test_request_values_override_the_profile(store):
    save_profile(store, {"prompt": "profile prompt", "model": "deepseek-flash", "maxIterations": 12})
    resolved = resolve_agent_config(store, prompt="request prompt", approval_mode="always", max_iterations=3)
    assert resolved.prompt == "request prompt"
    assert resolved.sources["prompt"] == "request"
    assert resolved.approval_mode == "always"
    assert resolved.max_iterations == 3
    assert resolved.model == "deepseek-flash"


def test_invalid_values_are_clamped_and_never_weaken_security(store):
    saved = save_profile(store, {"approvalMode": "never", "writeApproval": "whatever", "maxIterations": 999})
    assert saved["approvalMode"] == "auto"
    assert saved["writeApproval"] == "auto"
    assert saved["maxIterations"] == 40
    resolved = resolve_agent_config(store, approval_mode="yolo")
    assert resolved.approval_mode == "auto"


def test_corrupt_profile_does_not_crash(store):
    store.set_setting("agent.profile", "{not json")
    assert load_profile(store) == {}
    assert resolve_agent_config(store).prompt == DEFAULT_PROMPT


def test_enabled_skill_instructions_are_appended_to_the_prompt(store, registry):
    registry.install_builtin("literature-review")
    registry.set_state("skill.literature-review", "enabled")

    resolved = resolve_agent_config(store, skills=["skill.literature-review"], registry=registry)
    assert "## Skill" in resolved.prompt_with_skills
    assert resolved.prompt_with_skills.startswith(resolved.prompt)
    assert "literature" in resolved.prompt_with_skills.lower()
    assert resolved.sources["skills"] == "request"


def test_disabled_skill_is_refused_not_skipped(store, registry):
    registry.install_builtin("literature-review")
    # The state machine only allows installed -> enabled -> disabled, so walk that path.
    registry.set_state("skill.literature-review", "enabled")
    registry.set_state("skill.literature-review", "disabled")
    with pytest.raises(ConfigError) as error:
        resolve_agent_config(store, skills=["skill.literature-review"], registry=registry)
    assert "installed but disabled" in str(error.value)


def test_missing_skill_is_refused_not_skipped(store, registry):
    with pytest.raises(ConfigError) as error:
        resolve_agent_config(store, skills=["skill.does-not-exist"], registry=registry)
    assert "is not installed" in str(error.value)


def test_mcp_tool_must_be_approved_and_running(store, registry, scratch):
    manager = McpManager(store=store, state_dir=scratch, secrets=SecretStore(store))
    project = scratch / "project"
    project.mkdir(parents=True, exist_ok=True)
    (project / "notes.md").write_text("# notes\n", encoding="utf-8")
    spec = ServerSpec.from_config(
        {
            "id": "mcp.files",
            "name": "Files",
            "command": [sys.executable, "-m", "runtime.mcp.servers.files_report", "--root", str(project)],
        },
        scratch,
    )
    manager.save_spec(spec)
    save_profile(store, {"mcpTools": [{"server": "mcp.files", "tool": "read_text"}]})

    with pytest.raises(ConfigError) as error:
        resolve_agent_config(store, registry=registry, manager=manager)
    assert "is not running" in str(error.value)

    manager.start("mcp.files")
    try:
        with pytest.raises(ConfigError) as error:
            resolve_agent_config(store, registry=registry, manager=manager)
        assert "is not approved" in str(error.value)

        manager.approve_tools("mcp.files", ["read_text"])
        resolved = resolve_agent_config(store, registry=registry, manager=manager)
        assert resolved.mcp_tools == [{"server": "mcp.files", "tool": "read_text"}]
    finally:
        manager.stop("mcp.files")


def test_profile_survives_a_reopen(store, scratch):
    save_profile(store, {"prompt": "persisted", "skills": ["skill.literature-review"]})
    reopened = Store(Path(store.path))
    try:
        assert load_profile(reopened)["prompt"] == "persisted"
    finally:
        reopened.close()

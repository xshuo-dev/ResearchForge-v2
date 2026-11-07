"""P2-15: one resolved agent configuration from prompt, model, skills and tool grants.

The point of this module is that nothing downstream has to guess. A run is started either
with an explicit request or with the saved profile, and the resolver either returns a fully
resolved configuration or raises with the exact reason it could not:

* a skill that is installed but disabled is refused, not silently skipped;
* a skill that is missing is refused, not silently skipped;
* an MCP tool that is not approved on a running server is refused, not silently dropped.

Silently dropping requests is how a configuration screen starts lying to the operator.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

PROFILE_KEY = "agent.profile"
DEFAULT_PROMPT = "Work inside this project directory. Use the tools you are given and report what really happened."
MAX_SKILL_CHARS = 200_000


class ConfigError(RuntimeError):
    """A configuration that cannot be honoured as written."""


@dataclass
class ResolvedAgentConfig:
    prompt: str
    model: str
    approval_mode: str
    max_iterations: int
    write_approval: str
    skills: list[str] = field(default_factory=list)
    mcp_tools: list[dict[str, str]] = field(default_factory=list)
    prompt_with_skills: str = ""
    sources: dict[str, str] = field(default_factory=dict)

    def describe(self) -> dict[str, Any]:
        return {
            "prompt": self.prompt,
            "model": self.model,
            "approvalMode": self.approval_mode,
            "maxIterations": self.max_iterations,
            "writeApproval": self.write_approval,
            "skills": list(self.skills),
            "mcpTools": [dict(item) for item in self.mcp_tools],
            "promptWithSkills": self.prompt_with_skills,
            "sources": dict(self.sources),
        }


def load_profile(store: Any) -> dict[str, Any]:
    raw = store.get_setting(PROFILE_KEY)
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def save_profile(store: Any, payload: dict[str, Any]) -> dict[str, Any]:
    cleaned = _clean(payload)
    store.set_setting(PROFILE_KEY, json.dumps(cleaned, ensure_ascii=False))
    store.audit("agent_profile_saved", {"keys": sorted(cleaned)})
    return cleaned


def _clean(payload: dict[str, Any]) -> dict[str, Any]:
    approval = str(payload.get("approvalMode") or "auto")
    if approval not in {"auto", "always"}:
        approval = "auto"
    write_approval = str(payload.get("writeApproval") or "auto")
    if write_approval not in {"auto", "always"}:
        write_approval = "auto"
    try:
        iterations = int(payload.get("maxIterations") or 8)
    except (TypeError, ValueError):
        iterations = 8
    iterations = max(1, min(40, iterations))
    skills = [str(item) for item in payload.get("skills") or [] if str(item).strip()]
    mcp_tools = []
    for item in payload.get("mcpTools") or []:
        if isinstance(item, dict) and item.get("server") and item.get("tool"):
            mcp_tools.append({"server": str(item["server"]), "tool": str(item["tool"])})
    return {
        "prompt": str(payload.get("prompt") or DEFAULT_PROMPT)[:4000],
        "model": str(payload.get("model") or ""),
        "approvalMode": approval,
        "maxIterations": iterations,
        "writeApproval": write_approval,
        "writeApprovalMode": write_approval,
        "skills": skills,
        "mcpTools": mcp_tools,
    }


def resolve_agent_config(
    store: Any,
    *,
    prompt: str | None = None,
    model: str | None = None,
    approval_mode: str | None = None,
    max_iterations: int | None = None,
    skills: list[str] | None = None,
    registry: Any = None,
    manager: Any = None,
) -> ResolvedAgentConfig:
    """Merge the request over the saved profile and verify every referenced extension."""

    profile = _clean(load_profile(store))
    resolved = ResolvedAgentConfig(
        prompt=(prompt or profile["prompt"]).strip() or DEFAULT_PROMPT,
        model=(model or profile["model"] or "").strip(),
        approval_mode=approval_mode if approval_mode in {"auto", "always"} else profile["approvalMode"],
        max_iterations=max(1, min(40, int(max_iterations or profile["maxIterations"]))),
        write_approval=profile["writeApproval"],
        skills=list(skills if skills is not None else profile["skills"]),
        mcp_tools=list(profile["mcpTools"]),
        sources={
            "prompt": "request" if prompt else "profile",
            "model": "request" if model else ("profile" if profile["model"] else "provider"),
            "skills": "request" if skills is not None else "profile",
        },
    )

    chunks: list[str] = []
    for skill_id in resolved.skills:
        if registry is None:
            raise ConfigError(f"no skill registry is available for {skill_id}")
        enabled = {item["id"]: item for item in registry.skill_summaries()}
        record = enabled.get(skill_id)
        if record is None:
            raise ConfigError(f"skill {skill_id} is not installed")
        if not record.get("enabled"):
            raise ConfigError(f"skill {skill_id} is installed but disabled")
        document = registry.instructions(skill_id)
        body = str(document.get("instructions") or "")[:MAX_SKILL_CHARS]
        chunks.append(f"## Skill {record.get('name') or skill_id} ({skill_id})\n\n{body.strip()}\n")

    resolved.prompt_with_skills = resolved.prompt + ("\n\n" + "\n".join(chunks) if chunks else "")

    for pair in resolved.mcp_tools:
        server, tool = pair["server"], pair["tool"]
        if manager is None:
            raise ConfigError(f"no MCP manager is available for {server}")
        status = {item["id"]: item for item in manager.status()["servers"]}
        entry = status.get(server)
        if entry is None:
            raise ConfigError(f"MCP server {server} is not configured")
        if not entry.get("running"):
            raise ConfigError(f"MCP server {server} is not running")
        if tool not in entry.get("approved", {}):
            raise ConfigError(f"tool {tool} is not approved on {server}")
    return resolved

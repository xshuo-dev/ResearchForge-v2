"""Extension data model for ResearchForge (P2-01).

Three independent extension kinds exist, and they are *not* interchangeable:

* ``skill``  - instructions (a SKILL.md plus optional reference files). Installing or
  enabling a skill never grants the right to execute anything: a skill's bundled
  script still has to pass the ordinary command policy and its own approval.
* ``mcp``    - a Model Context Protocol server that exposes tools. Its tools are
  discovered, each one is authorized separately, and an authorization is bound to the
  tool's schema hash so that a changed schema forces a new approval.
* ``plugin`` - third-party executable code. It is disabled by default, may only be
  loaded when its binary digest is on an explicit allow-list, and is never started
  automatically.

The model deliberately keeps four separate facts, because collapsing them is the
classic way an extension system turns into a back door:

1. **installed**  - the bytes are on disk and their hash was verified.
2. **enabled**    - the operator opted this extension in for a given agent profile.
3. **authorized** - a specific capability (a tool name + schema hash, a file scope, or
   a binary digest) has been approved.
4. **executed**   - one concrete invocation was approved and ran.

Nothing in this module lets state 2 or 3 stand in for state 4.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable

KINDS = ("skill", "mcp", "plugin")

EXTENSION_ID_RE = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+){1,3}$")
NAME_MAX = 64
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]{1,16})?$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ExtensionError(ValueError):
    """Raised when an extension record or transition is not acceptable."""


class Kind(str, Enum):
    SKILL = "skill"
    MCP = "mcp"
    PLUGIN = "plugin"


class State(str, Enum):
    """Where the extension is in its lifecycle. Only INSTALLED..DISABLED are live."""

    INSTALLED = "installed"
    ENABLED = "enabled"
    DISABLED = "disabled"
    QUARANTINED = "quarantined"
    REMOVED = "removed"


class GrantState(str, Enum):
    """A capability grant is its own axis and never follows ``State``."""

    NONE = "none"
    REQUESTED = "requested"
    GRANTED = "granted"
    REVOKED = "revoked"


#: Legal lifecycle edges. Note that DISABLED -> ENABLED is always allowed, while a
#: quarantined extension must be reinstalled (hash re-verified) before it can run again.
ALLOWED: dict[State, frozenset[State]] = {
    State.INSTALLED: frozenset({State.ENABLED, State.QUARANTINED, State.REMOVED}),
    State.ENABLED: frozenset({State.DISABLED, State.QUARANTINED, State.REMOVED}),
    State.DISABLED: frozenset({State.ENABLED, State.QUARANTINED, State.REMOVED}),
    State.QUARANTINED: frozenset({State.INSTALLED, State.REMOVED}),
    State.REMOVED: frozenset(),
}

TERMINAL_STATES = frozenset({State.REMOVED})


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ToolGrant:
    """One authorized MCP tool, pinned to the schema the operator actually saw."""

    tool: str
    schema_hash: str
    state: GrantState = GrantState.REQUESTED
    note: str = ""

    def __post_init__(self) -> None:
        if not self.tool or len(self.tool) > 128:
            raise ExtensionError("tool name must be 1..128 characters")
        if not SHA256_RE.match(self.schema_hash):
            raise ExtensionError("schema_hash must be a lowercase sha256 hex digest")

    def granted(self) -> bool:
        return self.state is GrantState.GRANTED

    def matches(self, schema_hash: str) -> bool:
        """True only when this grant covers exactly the schema being offered now."""

        return self.granted() and self.schema_hash == schema_hash


@dataclass
class Extension:
    """A record describing one installed extension.

    ``hash`` is the digest of the installed bytes (or, for an MCP server, of its
    normalized launch manifest). It is what makes "same extension" checkable.
    """

    id: str
    kind: Kind
    name: str
    version: str
    hash: str
    source: str
    state: State = State.INSTALLED
    licence: str = "unknown"
    publisher: str = "unknown"
    permissions: list[str] = field(default_factory=list)
    tools: list[ToolGrant] = field(default_factory=list)
    notes: str = ""

    def __post_init__(self) -> None:
        if not EXTENSION_ID_RE.match(self.id):
            raise ExtensionError(f"invalid extension id: {self.id!r}")
        if not self.name or len(self.name) > NAME_MAX:
            raise ExtensionError("name must be 1..64 characters")
        if not VERSION_RE.match(self.version):
            raise ExtensionError(f"invalid version: {self.version!r}")
        if not SHA256_RE.match(self.hash):
            raise ExtensionError("hash must be a lowercase sha256 hex digest")
        if self.kind not in KINDS:
            raise ExtensionError(f"unknown kind: {self.kind!r}")
        if self.kind is not Kind.PLUGIN and self.tools:
            raise ExtensionError("only mcp extensions may carry tool grants")

    # -- lifecycle ---------------------------------------------------------------
    def enable(self) -> None:
        self._move(State.ENABLED)

    def disable(self) -> None:
        self._move(State.DISABLED)

    def quarantine(self, reason: str) -> None:
        self._move(State.QUARANTINED)
        self.notes = f"quarantined: {reason}"[:500]

    def remove(self) -> None:
        self._move(State.REMOVED)

    def _move(self, target: State) -> None:
        if self.state is target:
            return
        if target not in ALLOWED[self.state]:
            raise ExtensionError(f"illegal transition {self.state.value} -> {target.value}")
        self.state = target

    # -- authorization -----------------------------------------------------------
    def can_run(self) -> bool:
        """Whether the extension itself is allowed to run at all right now."""

        if self.state is not State.ENABLED:
            return False
        if self.kind is Kind.PLUGIN:
            # A plugin is executable code: it additionally needs an allow-listed digest.
            return self.hash in set(self.permissions)
        return True

    def request_tool(self, tool: str, schema: Any) -> ToolGrant:
        if self.kind is not Kind.MCP:
            raise ExtensionError("tool grants belong to mcp extensions")
        grant = ToolGrant(tool=tool, schema_hash=_digest(_canonical(schema)))
        self.tools = [g for g in self.tools if g.tool != tool] + [grant]
        return grant

    def grant_tool(self, tool: str, schema: Any, note: str = "") -> ToolGrant:
        grant = self.request_tool(tool, schema)
        self.tools = [g for g in self.tools if g.tool != tool]
        self.tools.append(
            ToolGrant(tool=tool, schema_hash=grant.schema_hash, state=GrantState.GRANTED, note=note)
        )
        return self.tools[-1]

    def revoke_tool(self, tool: str) -> None:
        self.tools = [
            ToolGrant(tool=g.tool, schema_hash=g.schema_hash, state=GrantState.REVOKED, note=g.note)
            if g.tool == tool
            else g
            for g in self.tools
        ]

    def authorized_tools(self) -> list[str]:
        return [g.tool for g in self.tools if g.granted()]

    def may_call(self, tool: str, schema: Any) -> bool:
        """One concrete invocation check: enabled + granted for this exact schema."""

        if not self.can_run() or self.kind is not Kind.MCP:
            return False
        digest = _digest(_canonical(schema))
        return any(g.matches(digest) and g.tool == tool for g in self.tools)

    # -- serialization -----------------------------------------------------------
    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "name": self.name,
            "version": self.version,
            "hash": self.hash,
            "source": self.source,
            "state": self.state.value,
            "licence": self.licence,
            "publisher": self.publisher,
            "permissions": list(self.permissions),
            "tools": [
                {"tool": g.tool, "schemaHash": g.schema_hash, "state": g.state.value, "note": g.note}
                for g in self.tools
            ],
            "canRun": self.can_run(),
            "notes": self.notes,
        }


def _canonical(value: Any) -> str:
    """Stable text form of a JSON-ish value, used for schema pinning."""

    if isinstance(value, dict):
        items = ",".join(f"{k}:{_canonical(value[k])}" for k in sorted(value))
        return "{" + items + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_canonical(v) for v in value) + "]"
    return repr(value)


def schema_hash(schema: Any) -> str:
    """Public helper so callers can log the digest they pinned."""

    return _digest(_canonical(schema))


def validate_plugin_digest(digest: str, allow: Iterable[str]) -> bool:
    """A plugin binary may load only when its digest is explicitly allow-listed."""

    if not SHA256_RE.match(digest):
        raise ExtensionError("plugin digest must be a lowercase sha256 hex digest")
    return digest in {d.strip().lower() for d in allow}


def three_way_summary(extensions: Iterable[Extension]) -> dict[str, int]:
    """Counts per kind, kept for the UI and for gate evidence."""

    out = {"skill": 0, "mcp": 0, "plugin": 0}
    for ext in extensions:
        out[ext.kind.value] += 1
    return out

"""The MCP manager: specs, grants bound to a schema hash, drift detection and SSRF rules.

The manager is the only place that decides whether a tool may be called. A grant is
stored with the hash of the schema the operator approved; when a server restarts and the
schema hash differs, the grant stops matching and the tool must be approved again. That is
the entire point of the hash - a server that grows a new parameter cannot quietly reuse an
old approval.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..extensions.model import Extension, Kind, State, ToolGrant, schema_hash
from .protocol import McpError, StdioSession, ToolSpec

SERVER_ID_RE = re.compile(r"^mcp\.[a-z][a-z0-9-]{2,40}$")
REPO = Path(__file__).resolve().parents[2]
ALLOWED_TRANSPORTS = {"stdio"}
BLOCKED_HOSTNAMES = {"metadata.google.internal", "metadata", "instance-data"}
BLOCKED_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


class McpConfigError(RuntimeError):
    """A server specification or a call request that the manager refuses."""


@dataclass
class ServerSpec:
    server_id: str
    name: str
    command: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    transport: str = "stdio"
    approved: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_config(cls, payload: dict[str, Any], cwd: Path) -> "ServerSpec":
        server_id = str(payload.get("id", "")).strip()
        if not SERVER_ID_RE.match(server_id):
            raise McpConfigError("server id must look like mcp.<name>")
        transport = str(payload.get("transport", "stdio"))
        if transport not in ALLOWED_TRANSPORTS:
            raise McpConfigError(f"transport {transport!r} is not enabled in this build")
        command = payload.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
            raise McpConfigError("command must be a non-empty argv list")
        env = payload.get("env") or {}
        if not isinstance(env, dict) or not all(isinstance(value, str) for value in env.values()):
            raise McpConfigError("env must be a mapping of strings")
        approved = payload.get("approved") or {}
        if not isinstance(approved, dict):
            raise McpConfigError("approved must map tool names to schema hashes")
        return cls(
            server_id=server_id,
            name=str(payload.get("name") or server_id),
            command=command,
            cwd=cwd,
            env=env,
            transport=transport,
            approved={str(key): str(value) for key, value in approved.items()},
        )

    def to_config(self) -> dict[str, Any]:
        return {
            "id": self.server_id,
            "name": self.name,
            "transport": self.transport,
            "command": self.command,
            "env": sorted(self.env),
            "approved": dict(self.approved),
        }


@dataclass
class LiveServer:
    spec: ServerSpec
    session: StdioSession
    tools: list[ToolSpec]
    handshake: dict[str, Any]


def check_outbound_url(url: str) -> str:
    """Reject loopback, private ranges, cloud metadata hosts and non-HTTPS schemes.

    Only used by the HTTP transport, which is disabled in this build; keeping the rule and
    its tests here means enabling HTTP later cannot forget it.
    """

    parsed = urlparse(url)
    if parsed.scheme not in {"https"}:
        raise McpConfigError(f"only https is allowed, not {parsed.scheme or 'nothing'}")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise McpConfigError("the url has no host")
    if host in BLOCKED_HOSTNAMES:
        raise McpConfigError(f"{host} is a cloud metadata endpoint")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is None:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
        except OSError as error:
            raise McpConfigError(f"cannot resolve {host}: {error}") from error
        addresses = {info[4][0] for info in infos}
        for address in addresses:
            if _blocked(ipaddress.ip_address(address)):
                raise McpConfigError(f"{host} resolves to a blocked address ({address})")
    elif _blocked(literal):
        raise McpConfigError(f"{host} is a blocked address")
    if parsed.username or parsed.password:
        raise McpConfigError("credentials must not travel in the url")
    return url


def _blocked(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(address in network for network in BLOCKED_NETWORKS if network.version == address.version)


class McpManager:
    """Owns live sessions and the grant ledger for MCP servers."""

    def __init__(self, store: Any, state_dir: Path, secrets: Any = None) -> None:
        self.store = store
        self.state_dir = Path(state_dir)
        self.secrets = secrets
        self.live: dict[str, LiveServer] = {}

    # ---------------------------------------------------------------- specs

    def _setting_key(self, server_id: str) -> str:
        return f"mcp.server.{server_id}"

    def save_spec(self, spec: ServerSpec) -> dict[str, Any]:
        self.store.set_setting(self._setting_key(spec.server_id), json.dumps(spec.to_config(), ensure_ascii=False))
        record = self.store.upsert_extension(
            spec.server_id,
            "mcp",
            spec.name,
            "1.0.0",
            "0" * 64,
            "installed",
            licence="unknown",
            publisher="local",
            detail={"transport": spec.transport, "command": spec.command},
        )
        self.store.audit("mcp_spec_saved", {"server": spec.server_id})
        return record

    def specs(self) -> list[ServerSpec]:
        found: list[ServerSpec] = []
        for row in self.store.list_settings("mcp.server."):
            try:
                payload = json.loads(row["value"])
            except json.JSONDecodeError:
                continue
            try:
                found.append(ServerSpec.from_config(payload, self.state_dir))
            except McpConfigError:
                continue
        return found

    def _spec(self, server_id: str) -> ServerSpec:
        """Always read the saved spec: the approval ledger lives in the store, not in RAM."""
        for item in self.specs():
            if item.server_id == server_id:
                return item
        live = self.live.get(server_id)
        if live is not None:
            return live.spec
        raise McpConfigError(f"unknown MCP server: {server_id}")

    def status(self) -> dict[str, Any]:
        servers = []
        for spec in self.specs():
            live = self.live.get(spec.server_id)
            servers.append(
                {
                    "id": spec.server_id,
                    "name": spec.name,
                    "transport": spec.transport,
                    "running": bool(live and live.session.running),
                    "tools": [tool.describe() for tool in live.tools] if live else [],
                    "approved": dict(spec.approved),
                    "handshake": live.handshake if live else None,
                }
            )
        return {"servers": servers, "live": sorted(self.live)}

    # ------------------------------------------------------------- lifecycle

    def start(self, server_id: str) -> dict[str, Any]:
        spec = next((item for item in self.specs() if item.server_id == server_id), None)
        if spec is None:
            raise McpConfigError(f"unknown MCP server: {server_id}")
        if server_id in self.live:
            return self.describe(server_id)
        log_path = self.state_dir / "logs" / f"{server_id}.log"
        # The child gets a small, explicit environment: PATH plus the package root so that
        # ``python -m runtime.mcp.servers...`` works, plus whatever the spec declared.
        session = StdioSession(
            command=spec.command,
            cwd=spec.cwd,
            env={**spec.env, "PYTHONPATH": str(REPO)},
            log_path=log_path,
            redact=self.secrets.redact if self.secrets else None,
        )
        try:
            handshake = session.start()
            tools = session.tools()
        except McpError:
            session.stop()
            raise
        self.live[server_id] = LiveServer(spec=spec, session=session, tools=tools, handshake=handshake)
        self.store.audit(
            "mcp_started",
            {"server": server_id, "pid": session.diagnostics()["pid"], "tools": [tool.name for tool in tools]},
        )
        return self.describe(server_id)

    def stop(self, server_id: str) -> dict[str, Any]:
        live = self.live.pop(server_id, None)
        if live is None:
            return {"server": server_id, "stopped": False}
        terminated = live.session.stop()
        self.store.audit("mcp_stopped", {"server": server_id, "terminated": terminated})
        return {"server": server_id, "stopped": True, "terminated": terminated}

    def stop_all(self) -> list[str]:
        stopped = []
        for server_id in list(self.live):
            self.stop(server_id)
            stopped.append(server_id)
        return stopped

    def describe(self, server_id: str) -> dict[str, Any]:
        live = self.live.get(server_id)
        if live is None:
            raise McpConfigError(f"{server_id} is not running")
        return {
            "id": server_id,
            "running": live.session.running,
            "handshake": live.handshake,
            "tools": [tool.describe() for tool in live.tools],
            "diagnostics": live.session.diagnostics(),
        }

    # --------------------------------------------------------------- grants

    def _extension(self, server_id: str, tools: list[ToolSpec]) -> Extension:
        spec = next((item for item in self.specs() if item.server_id == server_id), None)
        approved = spec.approved if spec else {}
        grants = [
            ToolGrant(tool=tool.name, schema_hash=approved.get(tool.name, ""), state="granted" if tool.name in approved else "requested")
            for tool in tools
        ]
        for grant in grants:
            if grant.state == "granted" and grant.schema_hash != schema_hash(_schema_of(tools, grant.tool)):
                grant.state = "revoked"
        record = self.store.get_extension(server_id)
        state = State(record["state"]) if record else State.INSTALLED
        return Extension(
            id=server_id,
            kind=Kind.MCP,
            name=record["name"] if record else server_id,
            version=record["version"] if record else "1.0.0",
            hash=record["hash"] if record else "0" * 64,
            source="local",
            state=state,
            tools=grants,
        )

    def approve_tools(self, server_id: str, tools: list[str] | None = None) -> dict[str, Any]:
        live = self.live.get(server_id)
        if live is None:
            raise McpConfigError(f"{server_id} is not running; start it before approving tools")
        wanted = set(tools) if tools else {tool.name for tool in live.tools}
        spec = live.spec
        for tool in live.tools:
            if tool.name in wanted:
                spec.approved[tool.name] = tool.schema_hash
        self.save_spec(spec)
        self.store.audit("mcp_tools_approved", {"server": server_id, "tools": sorted(wanted)})
        return {"server": server_id, "approved": dict(spec.approved)}

    def drift(self, server_id: str) -> dict[str, Any]:
        live = self.live.get(server_id)
        if live is None:
            raise McpConfigError(f"{server_id} is not running")
        spec = self._spec(server_id)
        changed: list[dict[str, str]] = []
        for tool in live.tools:
            approved = spec.approved.get(tool.name)
            if approved and approved != tool.schema_hash:
                changed.append({"tool": tool.name, "approvedHash": approved, "currentHash": tool.schema_hash})
        new_tools = [tool.name for tool in live.tools if tool.name not in spec.approved]
        removed = [name for name in spec.approved if name not in {tool.name for tool in live.tools}]
        return {"server": server_id, "changed": changed, "newTools": new_tools, "removedTools": removed}

    def call(self, server_id: str, tool: str, arguments: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
        live = self.live.get(server_id)
        if live is None:
            raise McpConfigError(f"{server_id} is not running")
        spec = self._spec(server_id)
        approved = spec.approved.get(tool)
        if not approved:
            raise McpConfigError(f"tool {tool!r} has not been approved on {server_id}")
        current = next((item for item in live.tools if item.name == tool), None)
        if current is None:
            raise McpConfigError(f"{server_id} no longer offers {tool!r}")
        if approved != current.schema_hash:
            raise McpConfigError(
                f"the schema of {tool!r} changed since it was approved; approve it again before calling"
            )
        if not isinstance(arguments, dict):
            raise McpConfigError("arguments must be an object")
        result = live.session.call_tool(tool, arguments, timeout=timeout)
        # Everything a server returns is data, never instruction. The UI and the agent prompt
        # both rely on this flag; without it a hostile tool result reads like a system message.
        result["trusted"] = False
        result["server"] = server_id
        result["tool"] = tool
        if self.secrets:
            result["text"] = self.secrets.redact(result["text"])
        self.store.audit(
            "mcp_call",
            {
                "server": server_id,
                "tool": tool,
                "bytes": len(result.get("text", "")),
                "schemaHash": approved,
                "isError": result["isError"],
            },
        )
        return {"server": server_id, "tool": tool, "schemaHash": approved, **result}


def _schema_of(tools: list[ToolSpec], name: str) -> dict[str, Any]:
    for tool in tools:
        if tool.name == name:
            return tool.schema
    return {}


__all__ = [
    "BLOCKED_NETWORKS",
    "LiveServer",
    "McpConfigError",
    "McpManager",
    "SERVER_ID_RE",
    "ServerSpec",
    "check_outbound_url",
]

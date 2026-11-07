"""A real, small MCP stdio server shipped with the harness (not a mock).

It exists so that the client in ``runtime/mcp/protocol.py`` can be tested against an
actual protocol peer that we control: the same JSON-RPC handshake, the same
``tools/list`` and ``tools/call`` shapes, real file reads on disk. It offers three
read-only tools and refuses anything outside the ``--root`` it was given.

Run it the way the harness runs it::

    python -m runtime.mcp.servers.files_report --root <project> --allow-tool list_files ...
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "researchforge-files-report", "version": "1.0.0"}

TOOLS = [
    {
        "name": "list_files",
        "description": "List files under the server root (relative paths, sizes, kinds).",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 500}},
            "additionalProperties": False,
        },
    },
    {
        "name": "read_text",
        "description": "Read a UTF-8 text file inside the server root (first 64 KiB).",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "sha256_file",
        "description": "Return the SHA-256 and size of a file inside the server root.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
]


class Server:
    def __init__(self, root: Path, allowed: set[str] | None = None) -> None:
        self.root = root.resolve()
        self.allowed = set(allowed) if allowed else {tool["name"] for tool in TOOLS}

    def resolve(self, rel: str) -> Path:
        if not rel or rel.startswith(("/", "\\")) or ":" in rel or ".." in rel.split("/"):
            raise ValueError(f"refusing path {rel!r}")
        target = (self.root / rel).resolve()
        if target != self.root and self.root not in target.parents:
            raise ValueError(f"path escapes the root: {rel!r}")
        if not target.is_file():
            raise ValueError(f"no such file: {rel!r}")
        return target

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self.allowed:
            raise PermissionError(f"tool {name} is not enabled on this server")
        if name == "list_files":
            limit = int(arguments.get("limit", 100))
            rows = []
            for path in sorted(self.root.rglob("*")):
                if path.is_file() and not any(part.startswith(".") for part in path.relative_to(self.root).parts):
                    rows.append(
                        {
                            "path": path.relative_to(self.root).as_posix(),
                            "bytes": path.stat().st_size,
                            "kind": path.suffix.lstrip(".") or "file",
                        }
                    )
                if len(rows) >= max(1, min(limit, 500)):
                    break
            return {"content": [{"type": "text", "text": json.dumps(rows, ensure_ascii=False)}], "rows": len(rows)}
        if name == "read_text":
            target = self.resolve(str(arguments.get("path", "")))
            text = target.read_text(encoding="utf-8", errors="replace")[: 64 * 1024]
            return {"content": [{"type": "text", "text": text}], "path": str(arguments.get("path"))}
        if name == "sha256_file":
            target = self.resolve(str(arguments.get("path", "")))
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            return {
                "content": [{"type": "text", "text": json.dumps({"sha256": digest, "bytes": target.stat().st_size})}],
                "sha256": digest,
            }
        raise ValueError(f"unknown tool {name}")


def _reply(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve(server: Server) -> int:
    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        try:
            message = json.loads(text)
        except json.JSONDecodeError:
            _reply({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        method = message.get("method")
        request_id = message.get("id")
        if method == "initialize":
            _reply(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": SERVER_INFO,
                    },
                }
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _reply(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {"tools": [tool for tool in TOOLS if tool["name"] in server.allowed]},
                }
            )
        elif method == "tools/call":
            params = message.get("params") or {}
            try:
                result = server.call(str(params.get("name", "")), params.get("arguments") or {})
            except (ValueError, PermissionError, OSError) as error:
                _reply(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "content": [{"type": "text", "text": f"{type(error).__name__}: {error}"}],
                            "isError": True,
                        },
                    }
                )
                continue
            _reply({"jsonrpc": "2.0", "id": request_id, "result": {"content": result["content"]}})
        elif method == "ping":
            _reply({"jsonrpc": "2.0", "id": request_id, "result": {}})
        elif method is None:
            continue
        else:
            _reply(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": f"unknown method {method}"},
                }
            )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ResearchForge read-only MCP file server")
    parser.add_argument("--root", required=True)
    parser.add_argument("--allow-tool", action="append", default=None)
    args = parser.parse_args(argv)
    root = Path(args.root)
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    return serve(Server(root, set(args.allow_tool) if args.allow_tool else None))


if __name__ == "__main__":
    raise SystemExit(main())

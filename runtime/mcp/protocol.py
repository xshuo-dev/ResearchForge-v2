"""A small, strict MCP client over stdio (P2-08/P2-09/P2-10).

Why our own transport instead of a framework: the harness needs four things a generic
client does not give us out of the box - a hard per-request deadline, a stderr log that is
redacted before it is stored, a tool grant bound to the schema the operator saw, and a
stop that leaves no child processes behind on Windows. Those are the parts that fail
dangerously, so they are the parts we own.

Messages are newline-delimited JSON-RPC 2.0, which is what the MCP stdio transport
specifies. The client never spawns a shell: the command is an argv list.
"""

from __future__ import annotations
import logging

import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2025-06-18"
MAX_MESSAGE_BYTES = 4 * 1024 * 1024
DEFAULT_TIMEOUT = 20.0



_log = logging.getLogger(__name__)
class McpError(RuntimeError):
    """The server refused, timed out, or broke the protocol."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]

    @property
    def schema_hash(self) -> str:
        canonical = json.dumps(self.schema, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "schema": self.schema,
            "schemaHash": self.schema_hash,
        }


@dataclass
class StdioSession:
    """One live stdio MCP server, plus the deadlines and log plumbing around it."""

    command: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    timeout: float = DEFAULT_TIMEOUT
    log_path: Path | None = None
    redact: Any = None  # callable(str) -> str
    _proc: subprocess.Popen | None = None
    _lines: "queue.Queue[str | None]" = field(default_factory=queue.Queue, repr=False)
    _next_id: int = 0
    _stderr: list[str] = field(default_factory=list, repr=False)

    # ------------------------------------------------------------- lifecycle

    def start(self) -> dict[str, Any]:
        if self._proc is not None:
            raise McpError("this session is already running")
        if not self.command:
            raise McpError("an MCP server needs a command")
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        env.update(self.env)
        # CREATE_NO_WINDOW is a Windows-only Popen flag; passing it on POSIX raises
        # ValueError, which used to make every MCP server fail to start off Windows.
        spawn: dict[str, object] = {}
        if os.name == "nt":
            spawn["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        try:
            self._proc = subprocess.Popen(
                self.command,
                cwd=str(self.cwd),
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **spawn,
            )
        except OSError as error:
            raise McpError(f"could not start the MCP server: {type(error).__name__}: {error}") from error
        threading.Thread(target=self._pump_stdout, daemon=True).start()
        threading.Thread(target=self._pump_stderr, daemon=True).start()

        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"roots": {"listChanged": False}},
                "clientInfo": {"name": "researchforge-harness", "version": "1.0.0"},
            },
            timeout=max(self.timeout, 30.0),
        )
        negotiated = str(result.get("protocolVersion", ""))
        if not negotiated:
            self.stop()
            raise McpError("the server did not report a protocol version")
        self.notify("notifications/initialized", {})
        return {
            "protocolVersion": negotiated,
            "serverInfo": result.get("serverInfo", {}),
            "capabilities": result.get("capabilities", {}),
        }

    def stop(self) -> list[int]:
        terminated: list[int] = []
        proc = self._proc
        if proc is None:
            return terminated
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                import psutil

                parent = psutil.Process(proc.pid)
                for child in parent.children(recursive=True):
                    try:
                        child.kill()
                        terminated.append(child.pid)
                    except psutil.Error:
                        pass
                parent.kill()
                terminated.append(proc.pid)
            except Exception:  # pragma: no cover - defensive  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                _log.debug("suppressed exception at %s:%d: %s", __name__, 149, sys.exc_info()[1])
                proc.kill()
        finally:
            self._proc = None
        return terminated

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    # ------------------------------------------------------------- transport

    def _pump_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        for line in proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _pump_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        for line in proc.stderr:
            text = (self.redact or (lambda value: value))(line.rstrip())[:2000]
            self._stderr.append(text)
            del self._stderr[:-200]
            if self.log_path is not None:
                try:
                    self.log_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(self.log_path, "a", encoding="utf-8") as handle:
                        handle.write(text + "\n")
                except OSError:
                    pass

    def _send(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            raise McpError("the MCP server is not running")
        try:
            proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            proc.stdin.flush()
        except (BrokenPipeError, OSError) as error:
            raise McpError(f"the MCP server closed its input: {error}") from error

    def _read(self, deadline: float) -> dict[str, Any]:
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise McpError(f"the MCP server did not answer within {self.timeout:.0f}s")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                raise McpError(f"the MCP server did not answer within {self.timeout:.0f}s") from None
            if line is None:
                diagnostics = " | ".join(self._stderr[-3:]) or "no stderr output"
                raise McpError(f"the MCP server exited; last stderr: {diagnostics}")
            if len(line) > MAX_MESSAGE_BYTES:
                raise McpError("the MCP server sent an oversized message")
            text = line.strip()
            if not text:
                continue
            try:
                message = json.loads(text)
            except json.JSONDecodeError as error:
                raise McpError(f"the MCP server sent invalid JSON: {error}") from error
            if not isinstance(message, dict):
                raise McpError("the MCP server sent a non-object message")
            return message

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = time.time() + (timeout or self.timeout)
        while True:
            message = self._read(deadline)
            if message.get("id") != request_id:
                # Notifications and server-to-client requests arrive interleaved; ignore
                # anything that is not the reply we are waiting for.
                if "id" in message and message.get("method"):
                    self._send(
                        {
                            "jsonrpc": "2.0",
                            "id": message["id"],
                            "error": {"code": -32601, "message": "this client offers no server-side methods"},
                        }
                    )
                continue
            if "error" in message:
                error = message["error"]
                code = error.get("code") if isinstance(error, dict) else None
                detail = error.get("message") if isinstance(error, dict) else str(error)
                raise McpError(f"{method} failed ({code}): {detail}")
            result = message.get("result")
            if not isinstance(result, dict):
                raise McpError(f"{method} returned a non-object result")
            return result

    # ------------------------------------------------------------- MCP calls

    def tools(self) -> list[ToolSpec]:
        result = self.request("tools/list", {})
        raw = result.get("tools")
        if not isinstance(raw, list):
            raise McpError("tools/list did not return a list")
        specs: list[ToolSpec] = []
        for item in raw:
            if not isinstance(item, dict) or not item.get("name"):
                raise McpError("a tool entry has no name")
            schema = item.get("inputSchema")
            if not isinstance(schema, dict):
                schema = {}
            specs.append(
                ToolSpec(
                    name=str(item["name"]),
                    description=str(item.get("description", ""))[:2000],
                    schema=schema,
                )
            )
        return specs

    def call_tool(self, name: str, arguments: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        result = self.request(
            "tools/call",
            {"name": name, "arguments": arguments},
            timeout=timeout,
        )
        # A tool that refuses its input (for example a path outside its root) is a normal
        # MCP result with isError set, not a transport failure. Only timeouts and malformed
        # messages raise McpError, so the caller can tell "the server broke" from
        # "the tool said no".
        return {
            "content": result.get("content", []),
            "text": _flatten(result),
            "structured": result.get("structuredContent"),
            "isError": bool(result.get("isError")),
        }

    def diagnostics(self) -> dict[str, Any]:
        return {
            "pid": self._proc.pid if self._proc else None,
            "running": self.running,
            "stderrLines": len(self._stderr),
            "stderrTail": self._stderr[-5:],
        }


def _flatten(result: dict[str, Any]) -> str:
    chunks: list[str] = []
    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                chunks.append(str(item.get("text", "")))
            elif isinstance(item, dict):
                chunks.append(json.dumps(item, ensure_ascii=False)[:2000])
    return "\n".join(chunks)


__all__ = ["DEFAULT_TIMEOUT", "McpError", "PROTOCOL_VERSION", "StdioSession", "ToolSpec"]

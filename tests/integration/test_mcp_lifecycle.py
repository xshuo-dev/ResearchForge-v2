"""P2-09/P2-10/P2-11: a real stdio MCP server, its grants and its drift rules.

The server under test is ``runtime.mcp.servers.files_report`` - an actual MCP process that
speaks JSON-RPC over stdio. Nothing here fakes a transport: the handshake, ``tools/list``
and ``tools/call`` all cross a real pipe, and the file it reads is a real file on disk.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SERVER_ID = "mcp.files"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class Sidecar:
    def __init__(self, state_dir: Path, projects_root: Path) -> None:
        self.state_dir = state_dir
        self.projects_root = projects_root
        self.port = _free_port()
        self.token = "t" * 40
        self.proc = None
        self.start()

    def start(self) -> None:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO)
        env["PYTHONIOENCODING"] = "utf-8"
        env["RF_SIDECAR_TOKEN"] = self.token
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "runtime.sidecar",
                "--state-dir",
                str(self.state_dir),
                "--workspaces",
                str(self.state_dir / "workspaces"),
                "--projects-root",
                str(self.projects_root),
                "--port",
                str(self.port),
            ],
            env=env,
            cwd=str(REPO),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        line = self.proc.stdout.readline() if self.proc.stdout else ""
        if not line.strip().startswith("{"):
            self.proc.kill()
            raise RuntimeError(f"sidecar did not start: {line!r}")
        self.ready = json.loads(line)
        self.db = Path(self.ready["db"])

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            method=method,
            data=data,
            headers={"X-RF-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


@pytest.fixture()
def sidecar(scratch):
    state = scratch / "state"
    projects = scratch / "projects"
    (state / "workspaces").mkdir(parents=True)
    projects.mkdir(parents=True, exist_ok=True)
    server = Sidecar(state, projects)
    try:
        yield server
    finally:
        server.stop()


def _project_with_file(sidecar: Sidecar, name: str) -> tuple[str, Path]:
    status, body = sidecar.call("POST", "/v1/projects", {"name": name})
    assert status == 200, body
    project = body["project"]
    root = Path(project["root"])
    (root / "notes.md").write_text("# notes\n", encoding="utf-8")
    (root / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    return project["project_id"], root


def _register_server(sidecar: Sidecar, project_root: Path) -> dict:
    status, body = sidecar.call(
        "POST",
        "/v1/mcp/servers",
        {
            "id": SERVER_ID,
            "name": "Files report",
            "command": [
                sys.executable,
                "-m",
                "runtime.mcp.servers.files_report",
                "--root",
                str(project_root),
            ],
        },
    )
    assert status == 200, body
    return body


def test_stdio_server_handshake_and_tool_list(sidecar, scratch):
    _, root = _project_with_file(sidecar, "MCP 项目")
    _register_server(sidecar, root)

    status, body = sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/start")
    assert status == 200, body
    assert body["running"] is True
    names = [tool["name"] for tool in body["tools"]]
    assert names == ["list_files", "read_text", "sha256_file"]
    assert body["handshake"]["serverInfo"]["name"] == "researchforge-files-report"
    assert body["handshake"]["protocolVersion"]
    assert isinstance(body["diagnostics"]["pid"], int)

    status, listing = sidecar.call("GET", "/v1/mcp")
    assert status == 200
    assert [server["id"] for server in listing["servers"]] == [SERVER_ID]
    assert listing["servers"][0]["running"] is True

    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/stop")[0] == 200


def test_unapproved_tool_cannot_be_called(sidecar, scratch):
    _, root = _project_with_file(sidecar, "MCP 项目二")
    _register_server(sidecar, root)
    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/start")[0] == 200

    status, body = sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/call", {"tool": "read_text", "arguments": {"path": "notes.md"}})
    assert status == 403
    assert "has not been approved" in body["error"]

    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/stop")[0] == 200


def test_approved_tool_returns_real_file_content(sidecar, scratch):
    _, root = _project_with_file(sidecar, "MCP 项目三")
    _register_server(sidecar, root)
    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/start")[0] == 200

    status, approved = sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/approve", {})
    assert status == 200
    assert set(approved["approved"]) == {"list_files", "read_text", "sha256_file"}

    status, body = sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/call", {"tool": "read_text", "arguments": {"path": "notes.md"}})
    assert status == 200, body
    assert body["text"] == "# notes\n"
    assert body["isError"] is False

    status, listing = sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/call", {"tool": "list_files", "arguments": {}})
    assert status == 200
    entries = json.loads(listing["text"])
    assert {entry["path"] for entry in entries} == {"data.csv", "notes.md"}

    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/stop")[0] == 200


def test_tool_arguments_stay_inside_the_server_root(sidecar, scratch):
    _, root = _project_with_file(sidecar, "MCP 项目四")
    _register_server(sidecar, root)
    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/start")[0] == 200
    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/approve", {"tools": ["read_text"]})[0] == 200

    status, body = sidecar.call(
        "POST",
        f"/v1/mcp/{SERVER_ID}/call",
        {"tool": "read_text", "arguments": {"path": "../../Windows/win.ini"}},
    )
    assert status == 200, body
    assert body["isError"] is True
    assert "refusing path" in body["text"]

    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/stop")[0] == 200


def test_drift_is_reported_after_the_server_schema_changes(sidecar, scratch):
    """A grant is bound to the schema hash, so a changed schema must revoke it."""

    _, root = _project_with_file(sidecar, "MCP 项目五")
    _register_server(sidecar, root)
    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/start")[0] == 200
    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/approve", {"tools": ["list_files"]})[0] == 200
    assert sidecar.call("GET", f"/v1/mcp/{SERVER_ID}/drift")[1]["changed"] == []

    # Rewrite the stored schema hash as if the server had grown a parameter.
    import sqlite3

    connection = sqlite3.connect(sidecar.db)
    try:
        row = connection.execute(
            "SELECT key, value FROM settings WHERE key = ?", (f"mcp.server.{SERVER_ID}",)
        ).fetchone()
        payload = json.loads(row[1])
        payload["approved"]["list_files"] = "0" * 64
        connection.execute("UPDATE settings SET value = ? WHERE key = ?", (json.dumps(payload), row[0]))
        connection.commit()
    finally:
        connection.close()

    status, drift = sidecar.call("GET", f"/v1/mcp/{SERVER_ID}/drift")
    assert status == 200, drift
    assert len(drift["changed"]) == 1
    assert drift["changed"][0]["tool"] == "list_files"
    assert drift["changed"][0]["approvedHash"] == "0" * 64
    assert len(drift["changed"][0]["currentHash"]) == 64

    status, body = sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/call", {"tool": "list_files", "arguments": {}})
    assert status == 403
    assert "schema" in body["error"]

    assert sidecar.call("POST", f"/v1/mcp/{SERVER_ID}/stop")[0] == 200


def test_unknown_server_and_bad_transport_are_refused(sidecar, scratch):
    status, body = sidecar.call("POST", "/v1/mcp/mcp.missing/start")
    assert status == 400
    assert "unknown MCP server" in body["error"]

    status, body = sidecar.call(
        "POST",
        "/v1/mcp/servers",
        {"id": "mcp.remote", "name": "Remote", "transport": "http", "command": [sys.executable]},
    )
    assert status == 400
    assert "needs a url" in body["error"]

    status, body = sidecar.call(
        "POST",
        "/v1/mcp/servers",
        {"id": "mcp.remote", "name": "Remote", "transport": "carrier-pigeon", "command": [sys.executable]},
    )
    assert status == 400
    assert "not enabled in this build" in body["error"]

    status, body = sidecar.call("POST", "/v1/mcp/servers", {"id": "bad id", "command": [sys.executable]})
    assert status == 400

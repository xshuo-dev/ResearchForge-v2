"""RC22: negative tests for the three audit security fixes (S-01..S-03).

S-01 — the SSE stream must enforce project view permission on the task's
project before any frame is written (the path-shaped RBAC guard does not cover
/v1/stream because the task id lives in a query string).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _spawn(scratch: Path, token: str = "f" * 40):
    env = __import__("os").environ.copy()
    env["RF_SIDECAR_TOKEN"] = token
    proc = subprocess.Popen(
        [sys.executable, "-m", "runtime.sidecar", "--workspaces", str(REPO / "workspaces"),
         "--state-dir", str(scratch / "state"), "--port", "0",
         "--projects-root", str(scratch / "projects")],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", env=env, cwd=str(REPO),
    )
    line = proc.stdout.readline()
    ticket = json.loads(line)
    return proc, ticket["port"]


def _call(port: int, method: str, path: str, body=None, token: str = "f" * 40):
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-RF-Token": token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode() or "{}")


def test_stream_requires_view_permission_on_tasks_project(scratch):
    """A restricted principal (non-member) must not read another project's stream."""
    from runtime.sidecar.store import Store

    scratch = Path(scratch)
    proc, port = _spawn(scratch)
    try:
        # create two users: the launch owner (admin) and a plain member
        status, payload = _call(port, "POST", "/v1/projects", {"name": "secret"})
        assert status == 200, payload
        project = payload["project"]
        started = _call(port, "POST", "/v1/runs", {
            "projectId": project["project_id"],
            "title": "stream test",
            "argv": ["python", "-c", "pass"],
            "approvalMode": "auto",
            "timeoutSeconds": 15,
        })
        assert started[0] == 200, started
        task_id = started[1]["taskId"]

        # the launch owner's own task stream must NOT be refused (permission ok):
        # open a raw socket and confirm the first byte is an SSE 200 header.
        import socket as _socket
        raw = _socket.create_connection(("127.0.0.1", port), timeout=5)
        raw.sendall(
            f"GET /v1/stream?task={task_id} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            f"X-RF-Token: {'f' * 40}\r\n\r\n".encode("ascii")
        )
        first_line = raw.recv(200).decode("utf-8", errors="replace").splitlines()[0]
        assert "200" in first_line, first_line
        raw.close()

        # a non-member principal is refused before any frame
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/stream?task={task_id}",
            headers={"X-RF-Token": "f" * 40, "X-RF-User": "intruder"},
        )
        try:
            urllib.request.urlopen(request, timeout=5)
            raise AssertionError("stream for a foreign principal must be refused")
        except urllib.error.HTTPError as error:
            assert error.code == 403, error.code
        finally:
            proc.terminate()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def test_unknown_task_stream_is_404(scratch):
    scratch = Path(scratch)
    proc, port = _spawn(scratch)
    try:
        status, payload = _call(port, "GET", "/v1/stream?task=does-not-exist")
        assert status == 404, payload
    finally:
        proc.terminate()
        proc.wait(timeout=10)

"""The sidecar as a live harness: projects, runs, events and the SSE stream.

These tests start the real sidecar process, create a real project, and run a
real Python script through it. The event stream is consumed over server-sent
events - the same channel the desktop UI uses.
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TOKEN = "harness-test-token-" + "x" * 32

SCRIPT = """\
import csv, base64, time
rows = [{"a": i, "b": i * 2} for i in range(50)]
with open("dataset.csv", "w", newline="", encoding="utf-8") as fh:
    writer = csv.DictWriter(fh, fieldnames=["a", "b"])
    writer.writeheader()
    writer.writerows(rows)
open("report.md", "w", encoding="utf-8").write("# ok\\n")
open("run.log", "w", encoding="utf-8").write("done\\n")
open("result.png", "wb").write(base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
print("produced", len(rows))
"""

SLOW = """\
import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"])
time.sleep(90)
"""


def _call(port: int, path: str, method: str = "GET", payload=None, token: str | None = TOKEN):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data, method=method
    )
    request.add_header("X-RF-Token", token or "")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8") or "{}")


@pytest.fixture(scope="module")
def sidecar(scratch_session):
    state = scratch_session / "state"
    projects = scratch_session / "projects"
    state.mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ,
        RF_SIDECAR_TOKEN=TOKEN,
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="1",
        PYTHONPATH=str(REPO),
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "runtime.sidecar",
            "--workspaces",
            str(REPO / "workspaces"),
            "--state-dir",
            str(state),
            "--projects-root",
            str(projects),
        ],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    first = proc.stdout.readline()
    assert first, f"sidecar did not start: {proc.stderr.read()[:2000]}"
    ticket = json.loads(first)
    try:
        yield {"port": ticket["port"], "projects": projects, "proc": proc}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            proc.kill()


def _wait_state(port: int, task_id: str, wanted: set[str], timeout: float = 40.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = _call(port, f"/v1/tasks/{task_id}")
        if status == 200 and body["task"]["state"] in wanted:
            return body["task"]
        time.sleep(0.2)
    raise AssertionError(f"task {task_id} never reached {wanted}")


def test_host_diagnostics_are_real(sidecar):
    status, body = _call(sidecar["port"], "/v1/host")
    assert status == 200
    assert body["cpu"]["logical"] >= 1
    assert body["memory"]["totalBytes"] > 0
    assert body["python"]["version"].startswith("3.12")
    assert "gpu" in body and isinstance(body["gpu"], list)


def test_project_run_and_event_stream(sidecar):
    port = sidecar["port"]
    status, created = _call(port, "/v1/projects", "POST", {"name": "stream demo"})
    assert status == 200
    project = created["project"]
    root = Path(project["root"])
    assert str(root).startswith(str(sidecar["projects"]))
    (root / "make.py").write_text(SCRIPT, encoding="utf-8")

    status, started = _call(
        port,
        "/v1/runs",
        "POST",
        {
            "projectId": project["project_id"],
            "title": "streamed run",
            "argv": [sys.executable, "make.py"],
            "timeoutSeconds": 60,
        },
    )
    assert status == 200, started
    task_id = started["taskId"]

    # consume SSE from seq 0 like the UI does
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.putrequest("GET", f"/v1/stream?task={task_id}&since=0")
    conn.putheader("X-RF-Token", TOKEN)
    conn.endheaders()
    response = conn.getresponse()
    assert response.status == 200
    assert response.getheader("Content-Type", "").startswith("text/event-stream")

    events = []
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        line = response.readline()
        if not line:
            break
        text = line.decode("utf-8").strip()
        if text.startswith("data: "):
            events.append(json.loads(text[len("data: ") :]))
        if any(event.get("type") in {"task.completed", "task.failed"} for event in events):
            break
    conn.close()

    kinds = [event["type"] for event in events]
    assert kinds[0] == "task.created"
    assert "task.started" in kinds
    assert "tool.finished" in kinds
    assert "artifact.created" in kinds
    assert kinds[-1] in {"task.completed", "task.failed"}
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert {event["schema"] for event in events} == {"rf.task.event.v1"}

    # the run really produced files on disk
    for name in ("dataset.csv", "report.md", "run.log", "result.png"):
        assert (root / name).exists(), name

    status, body = _call(port, f"/v1/tasks/{task_id}/artifacts")
    assert status == 200
    assert {row["rel_path"] for row in body["artifacts"]} >= {"dataset.csv", "result.png"}


def test_cancel_through_http(sidecar):
    port = sidecar["port"]
    status, created = _call(port, "/v1/projects", "POST", {"name": "cancel demo"})
    project = created["project"]
    root = Path(project["root"])
    (root / "slow.py").write_text(SLOW, encoding="utf-8")

    status, started = _call(
        port,
        "/v1/runs",
        "POST",
        {
            "projectId": project["project_id"],
            "title": "slow",
            "argv": [sys.executable, "slow.py"],
            "timeoutSeconds": 120,
        },
    )
    assert status == 200
    task_id, run_id = started["taskId"], started["runId"]
    time.sleep(1.5)
    status, cancelled = _call(port, f"/v1/runs/{run_id}/cancel", "POST", {"reason": "test"})
    assert status == 200, cancelled
    assert cancelled["state"] in {"cancelled", "failed_cancellation"}
    task = _wait_state(port, task_id, {"cancelled", "failed_cancellation"})
    kinds = [event["type"] for event in task["events"]]
    assert "task.interrupted" in kinds
    assert "task.cancelled" in kinds


def test_unknown_run_action_is_404(sidecar):
    status, body = _call(sidecar["port"], "/v1/runs/run_doesnotexist/launch", "POST", {})
    assert status in {400, 404}
    assert "error" in body

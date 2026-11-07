"""P1-16 agent profile, and P1-13 hard timeout watchdog.

The profile tests run a real sidecar. The watchdog is covered twice: once with
an injected adapter (so the timing logic is exercised on every CI run, no model
needed) and once against the real model channel when a key is present.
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

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            method=method,
            data=data,
            headers={"X-RF-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    def restart(self) -> None:
        self.stop()
        self.start()

    def stop(self) -> None:
        if self.proc is None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture()
def sidecar(scratch: Path):
    state = scratch / "state"
    projects = scratch / "projects"
    (state / "workspaces").mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    server = Sidecar(state, projects)
    try:
        yield server
    finally:
        server.stop()


def test_profile_round_trips_and_survives_a_restart(sidecar):
    profile = {
        "prompt": "Write a short plan, then run one python command.",
        "model": "deepseek-flash",
        "approvalMode": "always",
        "maxIterations": 6,
        "writeApproval": "always",
    }
    status, saved = sidecar.call("PUT", "/v1/agent/profile", profile)
    assert status == 200, saved
    assert saved["profile"]["model"] == "deepseek-flash"
    assert saved["profile"]["approvalMode"] == "always"
    assert saved["profile"]["maxIterations"] == 6
    assert saved["profile"]["writeApprovalMode"] == "always"

    status, again = sidecar.call("GET", "/v1/agent/profile")
    assert status == 200 and again["profile"]["prompt"] == profile["prompt"]

    sidecar.restart()
    status, restored = sidecar.call("GET", "/v1/agent/profile")
    assert status == 200
    assert restored["profile"]["model"] == "deepseek-flash"
    assert restored["profile"]["prompt"] == profile["prompt"]
    assert restored["profile"]["writeApprovalMode"] == "always"

    # A bad approval mode must not silently weaken the gate.
    status, coerced = sidecar.call("PUT", "/v1/agent/profile", {"approvalMode": "sometimes", "maxIterations": 999})
    assert status == 200
    assert coerced["profile"]["approvalMode"] == "auto"
    assert coerced["profile"]["maxIterations"] == 40


def test_watchdog_kills_a_turn_that_never_returns(scratch):
    """P1-13: the wall-clock limit is enforced by us, not by the model."""
    from runtime.harness import agent_runner

    class IdleAdapter:
        def __init__(self, config, recorder, task_id):
            self.recorder = recorder
            self.closed = False
            self.hard_stopped = False

        def build(self):
            self.recorder.record("runtime.log", {"level": "info", "message": "idle adapter ready"})

        def run_prompt(self, prompt):
            time.sleep(120)  # simulates a blocked command that never returns

        def is_waiting_for_confirmation(self):
            return False

        def close(self):
            self.closed = True

        def hard_stop(self):
            self.hard_stopped = True
            return {"closed": True}

    class Provider:
        name = "test"
        base_url = "http://127.0.0.1:1"
        model = "test-model"

        def require_key(self):
            return "test-key"

    from runtime.sidecar.store import Store

    store = Store(scratch / "store")
    runner = agent_runner.AgentRunner(store, provider_factory=Provider, adapter_factory=IdleAdapter)
    root = scratch / "project"
    root.mkdir()
    project = store.add_project("watchdog", str(root))
    try:
        started = runner.start(
            project["project_id"], "timeout", "sleep forever", approval_mode="auto", timeout_seconds=2
        )
        task_id = started["taskId"]
        deadline = time.time() + 25
        events = []
        while time.time() < deadline:
            events = store.events_page(task_id, limit=200)
            if any(item["type"] == "task.failed" for item in events):
                break
            time.sleep(0.3)
        types = [item["type"] for item in events]
        assert "task.failed" in types, types
        failed = next(item for item in events if item["type"] == "task.failed")
        assert failed["payload"]["classification"] == "timeout"
        assert store.get_task(task_id)["state"] == "failed"
    finally:
        runner.shutdown()


@pytest.mark.skipif(not os.environ.get("DEEPSEEK_API_KEY"), reason="needs DEEPSEEK_API_KEY")
def test_real_agent_turn_is_cut_off_by_the_deadline(sidecar):
    """P1-13 with the real model: a blocked terminal command cannot outlive the limit."""
    status, body = sidecar.call("POST", "/v1/projects", {"name": "Timeout project"})
    assert status == 200
    project_id = body["project"]["project_id"]

    prompt = (
        "Work inside this project directory. Run exactly one command:\n"
        'python -c "import time; print(\'started\'); time.sleep(900)"\n'
        "Then reply with one line saying the command finished."
    )
    status, started = sidecar.call(
        "POST",
        "/v1/agent/runs",
        {"projectId": project_id, "title": "deadline", "prompt": prompt, "approvalMode": "auto", "timeoutSeconds": 30},
    )
    assert status == 200, started
    run_id = started["runId"]

    run_started_at = time.time()
    deadline = time.time() + 180
    events = []
    while time.time() < deadline:
        status, payload = sidecar.call("GET", f"/v1/tasks/{started['taskId']}/events?limit=400")
        if status != 200:
            time.sleep(1)
            continue
        events = payload["events"]
        if any(item["type"] in ("task.failed", "task.completed") for item in events):
            break
        time.sleep(1)

    types = [item["type"] for item in events]
    assert "task.failed" in types, types
    failed = next(item for item in events if item["type"] == "task.failed")
    assert failed["payload"].get("classification") == "timeout", failed["payload"]

    import psutil

    # Scope the check to processes this run could have started. A machine-wide scan
    # would also pick up a sleeper orphaned by an *earlier* run, which turns a real
    # regression into a flake and a clean run into a failure. Everything is still
    # asserted: nothing started during this run may survive, and the task row must
    # agree with the event stream.
    started_at = started.get("startedAt") or run_started_at
    survivors = [
        proc.pid
        for proc in psutil.process_iter(["cmdline", "create_time"])
        if proc.info["cmdline"]
        and any("time.sleep(900)" in part for part in proc.info["cmdline"])
        and proc.info["create_time"] >= started_at - 1.0
    ]
    assert survivors == [], survivors
    status, task = sidecar.call("GET", f"/v1/tasks/{started['taskId']}")
    assert status == 200
    assert task["task"]["state"] == "failed", task["task"]
    assert run_id

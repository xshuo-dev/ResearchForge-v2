"""Real OpenHands agent runs through the sidecar HTTP surface.

These tests need a live model. They skip (never fake) when ``DEEPSEEK_API_KEY``
is not exported, so the offline suite keeps its meaning.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
KEY_PRESENT = bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
pytestmark = pytest.mark.skipif(not KEY_PRESENT, reason="DEEPSEEK_API_KEY is not exported")


def _start_sidecar(scratch: Path, token: str = "a" * 48):
    state = scratch / "state"
    projects = scratch / "projects"
    state.mkdir(parents=True, exist_ok=True)
    projects.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO)
    env["PYTHONUTF8"] = "1"
    process = subprocess.Popen(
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
            "--host",
            "127.0.0.1",
            "--port",
            "0",
        ],
        env={**env, "RF_SIDECAR_TOKEN": token},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(REPO),
    )
    line = process.stdout.readline()
    ready = json.loads(line)
    return process, ready, token


def _call(ready: dict, token: str, method: str, path: str, body=None):
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        f"http://127.0.0.1:{ready['port']}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-RF-Token": token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode() or "{}")


def _stream_until(ready: dict, token: str, task_id: str, predicate, timeout: float = 420.0) -> list[dict]:
    import urllib.request

    events: list[dict] = []
    request = urllib.request.Request(
        f"http://127.0.0.1:{ready['port']}/v1/stream?task={task_id}",
        headers={"X-RF-Token": token},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            events.append(event)
            if predicate(event, events):
                break
    return events


def test_agent_run_produces_real_events_and_artifacts(scratch):
    process, ready, token = _start_sidecar(scratch)
    try:
        project = _call(ready, token, "POST", "/v1/projects", {"name": "Agent Gate"})["project"]
        root = Path(project["root"])
        started = _call(
            ready,
            token,
            "POST",
            "/v1/agent/runs",
            {
                "projectId": project["project_id"],
                "title": "Two plus two",
                "prompt": (
                    "Run exactly one command: python -c \"print(2+2)\". "
                    "Then reply with one line: the number it printed."
                ),
                "approvalMode": "auto",
                "maxIterations": 6,
                "timeoutSeconds": 300,
            },
        )
        assert started["state"] == "running"
        events = _stream_until(
            ready,
            token,
            started["taskId"],
            lambda event, seen: event["type"] in {"task.completed", "task.failed", "task.cancelled"},
            420.0,
        )
        kinds = [event["type"] for event in events]
        assert "task.started" in kinds
        assert "tool.started" in kinds, kinds
        assert "tool.finished" in kinds, kinds
        assert "agent.message" in kinds, kinds
        assert kinds[-1] == "task.completed", kinds[-8:]

        seqs = [event["seq"] for event in events]
        assert seqs == sorted(seqs)
        assert len(set(seqs)) == len(seqs)
        assert all(event["schema"] == "rf.task.event.v1" for event in events)

        tool_finished = next(event for event in events if event["type"] == "tool.finished")
        assert "4" in json.dumps(tool_finished["payload"]), tool_finished["payload"]

        usage = [event for event in events if event["type"] == "token.usage"]
        assert usage, "the agent must report real token usage"
        assert usage[-1]["payload"]["cost_is_known"] is False
        assert usage[-1]["payload"]["accumulated_cost_usd"] is None

        artifacts = _call(ready, token, "GET", f"/v1/tasks/{started['taskId']}/artifacts")["artifacts"]
        # the prompt writes no file, so the interesting artifact is the conversation state
        assert isinstance(artifacts, list)
        assert root.exists()
    finally:
        process.terminate()
        process.wait(timeout=20)


def test_agent_run_can_be_cancelled_before_the_command_ends(scratch):
    process, ready, token = _start_sidecar(scratch)
    try:
        project = _call(ready, token, "POST", "/v1/projects", {"name": "Cancel Gate"})["project"]
        started = _call(
            ready,
            token,
            "POST",
            "/v1/agent/runs",
            {
                "projectId": project["project_id"],
                "title": "Long sleep",
                "prompt": (
                    "Run exactly one command in the foreground: "
                    "python -c \"import time; time.sleep(600)\". "
                    "It ends in ten minutes on its own."
                ),
                "approvalMode": "auto",
                "maxIterations": 6,
                "timeoutSeconds": 600,
            },
        )
        seen: list[dict] = []

        def collect() -> None:
            try:
                seen.extend(
                    _stream_until(
                        ready,
                        token,
                        started["taskId"],
                        lambda event, events: event["type"]
                        in {"task.completed", "task.failed", "task.cancelled", "task.cancellation_failed"},
                        420.0,
                    )
                )
            except Exception:  # noqa: BLE001 - the stream may close when we cancel
                pass

        reader = threading.Thread(target=collect, daemon=True)
        reader.start()

        deadline = time.time() + 300
        started_seen = False
        while time.time() < deadline and not started_seen:
            time.sleep(2.0)
            try:
                events = _call(ready, token, "GET", f"/v1/tasks/{started['taskId']}/events")["events"]
            except Exception:  # noqa: BLE001 - a poll may briefly race the writer
                continue
            started_seen = any(event["type"] == "tool.started" for event in events)
        assert started_seen, "the agent never started the command"

        begun = time.time()
        result = _call(ready, token, "POST", f"/v1/agent/runs/{started['runId']}/cancel", {"reason": "gate cancel"})
        # cancel must answer the operator immediately; the stop itself is asynchronous
        assert time.time() - begun < 30.0, "cancel must not block on the in-flight model call"
        assert result["state"] == "cancelling"

        terminal = None
        stop_deadline = time.time() + 180
        while time.time() < stop_deadline:
            time.sleep(1.0)
            try:
                events = _call(ready, token, "GET", f"/v1/tasks/{started['taskId']}/events")["events"]
            except Exception:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                continue
            kinds = [event["type"] for event in events]
            if kinds and kinds[-1] in {"task.cancelled", "task.cancellation_failed"}:
                terminal = events[-1]
                break
        assert terminal is not None, "the run never reached a terminal cancellation event"
        assert terminal["type"] == "task.cancelled", terminal
        assert isinstance(terminal["payload"].get("terminated_pids"), list)

        reader.join(timeout=30)
        kinds = [event["type"] for event in _call(ready, token, "GET", f"/v1/tasks/{started['taskId']}/events")["events"]]
        assert "task.interrupted" in kinds, kinds
        assert not any(kind == "task.cancellation_failed" for kind in kinds), kinds[-6:]
    finally:
        process.terminate()
        process.wait(timeout=20)

"""Real local runs through the harness: no model, no mocks (P1-01/06/07/08/11).

Each test starts the actual ``.venv`` interpreter as a child process. Nothing is
stubbed: if the process does not run, the test fails.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from runtime.harness.executor import pid_alive
from runtime.harness.runner import HarnessRunner, RunError
from runtime.sidecar.store import Store

SCRIPT = """\
import csv, json, random, subprocess, sys, time
random.seed(7)
rows = [{"i": i, "v": round(random.random(), 4)} for i in range(120)]
with open("dataset.csv", "w", newline="", encoding="utf-8") as fh:
    writer = csv.DictWriter(fh, fieldnames=["i", "v"])
    writer.writeheader()
    writer.writerows(rows)
open("report.md", "w", encoding="utf-8").write("# report\\n\\nrows=%d\\n" % len(rows))
open("run.log", "w", encoding="utf-8").write("stage=1\\nstage=2\\n")
# a real PNG (1x1) so the artifact sniffer sees an image
import base64
png = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
open("result.png", "wb").write(png)
print("ok rows=%d" % len(rows))
"""

SLOW = """\
import subprocess, sys, time, json
procs = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"]) for _ in range(2)]
json.dump({"parent": __import__("os").getpid(), "children": [p.pid for p in procs]}, open("pids.json", "w"))
time.sleep(120)
"""


def _wait_for(predicate, timeout=25.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


@pytest.fixture()
def harness(scratch: Path):
    store = Store(scratch / "db")
    root = scratch / "ws"
    root.mkdir(parents=True)
    project = store.add_project("demo", str(root))
    runner = HarnessRunner(store)
    try:
        yield store, runner, project, root
    finally:
        runner.shutdown("test teardown")
        store.close()


def test_real_run_produces_five_artifacts_and_events(harness):
    store, runner, project, root = harness
    (root / "make_outputs.py").write_text(SCRIPT, encoding="utf-8")

    started = runner.start(
        project_id=project["project_id"],
        title="local artifact run",
        argv=[sys.executable, "make_outputs.py"],
        timeout_seconds=60,
    )
    task_id, run_id = started["taskId"], started["runId"]

    state = _wait_for(lambda: (s := store.get_task(task_id)["state"]) in {"completed", "failed", "cancelled", "failed_cancellation"} and s)
    assert state == "completed", store.events_page(task_id, limit=50)

    run = store.get_run(run_id)
    assert run["exit_code"] == 0
    assert "ok rows=120" in run["stdout"]
    assert run["duration_ms"] is not None

    events = store.events_page(task_id, limit=200)
    kinds = [event["type"] for event in events]
    assert kinds[0] == "task.created"
    for required in ("task.started", "tool.started", "tool.finished", "task.completed"):
        assert required in kinds, kinds
    assert events == sorted(events, key=lambda e: e["seq"])
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert {e["schema"] for e in events} == {"rf.task.event.v1"}

    artifacts = {row["rel_path"] for row in store.list_artifacts(project["project_id"])}
    assert {"dataset.csv", "result.png", "report.md", "run.log", "make_outputs.py"} <= artifacts
    created = [e["payload"]["path"] for e in events if e["type"] == "artifact.created"]
    assert "dataset.csv" in created
    assert kinds.count("artifact.created") >= 5


def test_cancel_kills_the_whole_process_tree(harness):
    store, runner, project, root = harness
    (root / "slow.py").write_text(SLOW, encoding="utf-8")
    started = runner.start(
        project_id=project["project_id"],
        title="long running",
        argv=[sys.executable, "slow.py"],
        timeout_seconds=120,
    )
    task_id, run_id = started["taskId"], started["runId"]

    pids_file = root / "pids.json"
    assert _wait_for(lambda: pids_file.exists() and pids_file.stat().st_size > 0), "child never started"
    import json

    pids = json.loads(pids_file.read_text(encoding="utf-8"))
    tracked = [pids["parent"], *pids["children"]]
    assert all(pid_alive(pid) for pid in tracked)

    result = runner.cancel(run_id)
    assert result["state"] == "cancelled"
    assert result["cancelled"] is True
    assert result["survivors"] == []
    assert not any(pid_alive(pid) for pid in tracked), "a descendant survived the cancel"

    kinds = [e["type"] for e in store.events_page(task_id, limit=200)]
    assert "task.interrupted" in kinds
    assert "task.cancelled" in kinds


def test_denied_approval_has_no_side_effects(harness):
    store, runner, project, root = harness
    (root / "make_outputs.py").write_text(SCRIPT, encoding="utf-8")
    target = root / "should_not_exist.txt"

    started = runner.start(
        project_id=project["project_id"],
        title="approval gate",
        argv=[sys.executable, "make_outputs.py"],
        approval_mode="always",
        timeout_seconds=60,
    )
    task_id, run_id = started["taskId"], started["runId"]
    assert store.get_task(task_id)["state"] == "waiting_approval"
    assert store.pending_approvals(task_id)[0]["kind"] == "command"
    time.sleep(0.4)
    assert not target.exists()
    assert not (root / "dataset.csv").exists(), "the command ran before approval"

    runner.deny(run_id, "operator said no")
    assert store.get_task(task_id)["state"] == "failed"
    kinds = [e["type"] for e in store.events_page(task_id, limit=200)]
    assert "approval.denied" in kinds
    assert "task.failed" in kinds
    time.sleep(0.3)
    assert not (root / "dataset.csv").exists()


def test_approved_command_runs_after_the_decision(harness):
    store, runner, project, root = harness
    (root / "make_outputs.py").write_text(SCRIPT, encoding="utf-8")
    started = runner.start(
        project_id=project["project_id"],
        title="approval then run",
        argv=[sys.executable, "make_outputs.py"],
        approval_mode="always",
        timeout_seconds=60,
    )
    task_id, run_id = started["taskId"], started["runId"]
    assert store.get_task(task_id)["state"] == "waiting_approval"
    assert not (root / "dataset.csv").exists()

    runner.approve(run_id)
    state = _wait_for(lambda: (s := store.get_task(task_id)["state"]) in {"completed", "failed"} and s)
    assert state == "completed"
    assert (root / "dataset.csv").exists()
    kinds = [e["type"] for e in store.events_page(task_id, limit=200)]
    assert "approval.granted" in kinds


def test_path_escape_is_refused_before_anything_runs(harness):
    store, runner, project, root = harness
    with pytest.raises(RunError):
        runner.start(
            project_id=project["project_id"],
            title="escape",
            argv=[sys.executable, "..\\..\\escape.py"],
            timeout_seconds=30,
        )
    # A shell is never run silently: ["cmd", ...] is not allow-listed, so the
    # run parks for human approval instead of executing (SEC-04, SEC-12).
    escaped = runner.start(
        project_id=project["project_id"],
        title="shell",
        argv=["cmd", "/c", "whoami"],
        timeout_seconds=30,
    )
    shell_task = escaped["taskId"]
    assert store.get_task(shell_task)["state"] == "waiting_approval"
    assert store.pending_approvals(shell_task)[0]["kind"] == "command"
    runner.deny(escaped["runId"], "operator said no")
    assert store.get_task(shell_task)["state"] == "failed"


def test_timeout_stops_the_process(harness):
    store, runner, project, root = harness
    (root / "slow.py").write_text(SLOW, encoding="utf-8")
    started = runner.start(
        project_id=project["project_id"],
        title="timeout",
        argv=[sys.executable, "slow.py"],
        timeout_seconds=1.5,
    )
    task_id = started["taskId"]
    state = _wait_for(lambda: (s := store.get_task(task_id)["state"]) in {"failed", "completed"} and s, timeout=30)
    assert state == "failed"
    events = store.events_page(task_id, limit=200)
    assert any(e["type"] == "task.failed" and e["payload"].get("classification") == "timeout" for e in events)
    # the task row turns terminal inside the worker thread; the live registry is cleaned right
    # after, so poll instead of asserting on the same instant (this is a scheduling race, not a leak)
    gone = _wait_for(lambda: not runner.is_live(started["runId"]), timeout=10)
    assert gone is True

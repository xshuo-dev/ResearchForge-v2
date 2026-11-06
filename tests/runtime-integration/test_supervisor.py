"""TaskSupervisor: state machine, event log and cancellation semantics."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from runtime.supervisor.state import ALLOWED, IllegalTransition, TaskState, ensure_transition
from runtime.supervisor.supervisor import EventRecorder, TaskSupervisor, kill_descendants, pid_alive


def test_terminal_states_have_no_outgoing_edges():
    for state in (
        TaskState.COMPLETED,
        TaskState.CANCELLED,
        TaskState.FAILED,
        TaskState.FAILED_CANCELLATION,
    ):
        assert ALLOWED[state] == frozenset(), f"{state} must be terminal"


def test_illegal_transition_is_rejected():
    with pytest.raises(IllegalTransition):
        ensure_transition("task_x", TaskState.COMPLETED, TaskState.RUNNING)


def test_task_lifecycle_writes_gapless_log(task_workspace: Path):
    supervisor = TaskSupervisor()
    task = supervisor.create_task("do a small thing", task_workspace)
    supervisor.start(task)
    supervisor.complete(task, iteration=3)

    assert task.state is TaskState.COMPLETED
    log = task_workspace / "execution.log"
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [r["seq"] for r in records] == list(range(1, len(records) + 1))
    assert records[0]["type"] == "task.created"
    assert records[-1]["type"] == "task.completed"
    assert {r["task_id"] for r in records} == {task.id}


def test_event_types_not_in_contract_are_refused(task_workspace: Path):
    recorder = EventRecorder("task_y", task_workspace / "execution.log")
    with pytest.raises(ValueError):
        recorder.record("task.exploded")  # not an rf.task.event.v1 type
    recorder.record("runtime.log", {"message": "ok"})


def test_cancel_runs_graceful_then_hard_stop(task_workspace: Path):
    supervisor = TaskSupervisor()
    task = supervisor.create_task("long thing", task_workspace)
    supervisor.start(task)
    calls: list[str] = []
    task.on_cancel.append(lambda: calls.append("graceful"))
    task.on_hard_stop.append(lambda: calls.append("hard"))

    supervisor.cancel(task, reason="operator pressed stop", grace_seconds=0)

    assert calls == ["graceful", "hard"]
    assert task.state is TaskState.CANCELLED
    types = [e.type for e in task.recorder.events]
    assert "task.interrupted" in types and "task.cancelled" in types


def test_cancel_with_a_surviving_process_is_not_reported_as_cancelled(task_workspace: Path):
    """A stop that did not stop must never be recorded as a clean cancel."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        supervisor = TaskSupervisor()
        task = supervisor.create_task("blocking work", task_workspace)
        supervisor.start(task)
        task.tracked_pids.append(proc.pid)

        supervisor.cancel(task, reason="operator pressed stop", grace_seconds=0)

        assert task.state is TaskState.FAILED_CANCELLATION
        types = [e.type for e in task.recorder.events]
        assert "task.cancellation_failed" in types
        assert "task.cancelled" not in types
        failed = [e for e in task.recorder.events if e.type == "task.cancellation_failed"][0]
        assert proc.pid in failed.payload["survivors"]
    finally:
        proc.kill()
        proc.wait(timeout=10)


def test_cancel_after_the_tree_is_gone_records_a_clean_cancelled(task_workspace: Path):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    supervisor = TaskSupervisor()
    task = supervisor.create_task("blocking work", task_workspace)
    supervisor.start(task)
    task.tracked_pids.append(proc.pid)
    task.on_hard_stop.append(lambda: proc.kill())

    supervisor.cancel(task, reason="operator pressed stop", grace_seconds=0)
    proc.wait(timeout=10)

    assert task.state is TaskState.CANCELLED
    types = [e.type for e in task.recorder.events]
    assert "task.cancelled" in types
    assert "task.cancellation_failed" not in types


def test_kill_descendants_stops_the_whole_tree():
    """P0D-04: a blocking command and its children must all disappear."""
    parent = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import subprocess, sys, time\n"
            "kids=[subprocess.Popen([sys.executable,'-c','import time; time.sleep(120)']) for _ in range(2)]\n"
            "print(' '.join(str(k.pid) for k in kids), flush=True)\n"
            "time.sleep(120)",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    line = parent.stdout.readline().strip()
    kid_pids = [int(x) for x in line.split()] if line else []
    assert len(kid_pids) == 2, f"children did not start: {line!r}"
    tracked = [parent.pid, *kid_pids]
    assert all(pid_alive(pid) for pid in tracked)

    killed = kill_descendants(parent.pid)
    time.sleep(0.5)

    assert not pid_alive(parent.pid)
    assert not any(pid_alive(pid) for pid in kid_pids), "descendants survived the hard stop"
    assert set(tracked) <= set(killed) | {parent.pid}


def test_cancel_is_idempotent(task_workspace: Path):
    supervisor = TaskSupervisor()
    task = supervisor.create_task("long thing", task_workspace)
    supervisor.start(task)
    supervisor.cancel(task, grace_seconds=0)
    before = len(task.recorder.events)
    assert supervisor.cancel(task, grace_seconds=0) == []
    assert len(task.recorder.events) == before


def test_cancel_hook_failure_is_recorded_not_raised(task_workspace: Path):
    supervisor = TaskSupervisor()
    task = supervisor.create_task("long thing", task_workspace)
    supervisor.start(task)

    def boom() -> None:
        raise RuntimeError("teardown exploded")

    task.on_cancel.append(boom)
    supervisor.cancel(task, grace_seconds=0)
    assert task.state is TaskState.CANCELLED
    warnings = [e for e in task.recorder.events if e.type == "runtime.log" and e.payload.get("level") == "warning"]
    assert warnings, "a failing teardown hook must leave a warning event, not crash the stop"


def test_artifact_scan_emits_once_per_file(task_workspace: Path):
    supervisor = TaskSupervisor()
    task = supervisor.create_task("produce files", task_workspace)
    supervisor.start(task)
    content = b"a,b\n1,2\n"  # bytes, so Windows newline translation cannot skew the size
    (task_workspace / "dataset.csv").write_bytes(content)

    first = supervisor.scan_artifacts(task)
    second = supervisor.scan_artifacts(task)
    assert [a["path"] for a in first] == ["dataset.csv"]
    assert second == [], "an unchanged artifact must not be re-emitted"
    assert first[0]["sha256"]
    assert first[0]["bytes"] == len(content)

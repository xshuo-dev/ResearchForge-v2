"""P3.1 F-05: attempts are monotonic, bounded and never replayable by relapse."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from runtime.harness.durable import (
    DurableError,
    DurableState,
    DurableTaskEngine,
    RetryPolicy,
)
from runtime.sidecar.store import Store


def _running(
    engine: DurableTaskEngine, store: Store, project: dict[str, Any], task_id: str
) -> dict[str, Any]:
    engine.register(project["project_id"], "attempt", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    return store.add_run(task_id, 1, "probe", "cwd", state="running")


def test_retry_attempt_can_be_repeated_but_never_regress(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_att")
    assert engine.schedule_retry("task_att", attempt=1, error="transient") is True
    assert durable_store.get_task("task_att")["attempt_count"] == 1

    engine.transition("task_att", DurableState.RUNNING)
    assert engine.schedule_retry("task_att", attempt=1, error="first attempt failed again") is True
    assert durable_store.get_task("task_att")["attempt_count"] == 1

    engine.transition("task_att", DurableState.RUNNING)
    assert engine.schedule_retry("task_att", attempt=2, error="second attempt failed") is True
    assert durable_store.get_task("task_att")["attempt_count"] == 2

    engine.transition("task_att", DurableState.RUNNING)
    with pytest.raises(DurableError) as caught:
        engine.schedule_retry("task_att", attempt=1, error="stale")
    assert caught.value.code == "ATTEMPT_REGRESSION"
    assert durable_store.get_task("task_att")["attempt_count"] == 2
    assert engine.state("task_att") is DurableState.RUNNING


def test_exhausted_budget_cannot_be_reached_by_skipping_attempts(
    durable_store: Store, durable_project: dict[str, Any]
):
    engine = DurableTaskEngine(
        durable_store,
        retry_policy=RetryPolicy(max_attempts=2, base_delay_s=1),
        worker_id="budget",
    )
    _running(engine, durable_store, durable_project, "task_att_gap")

    # Attempt 3 would exhaust the budget, but attempt 1 and 2 never happened.
    # The engine must refuse the gap, not jump straight to FAILED.
    with pytest.raises(DurableError) as caught:
        engine.schedule_retry("task_att_gap", attempt=3, error="fabricated")
    assert caught.value.code == "ATTEMPT_GAP"
    assert engine.state("task_att_gap") is DurableState.RUNNING
    assert durable_store.get_task("task_att_gap")["attempt_count"] == 0

    assert engine.schedule_retry("task_att_gap", attempt=1, error="real") is True
    engine.transition("task_att_gap", DurableState.RUNNING)
    assert engine.schedule_retry("task_att_gap", attempt=2, error="fatal") is False
    assert engine.state("task_att_gap") is DurableState.FAILED
    assert durable_store.get_task("task_att_gap")["attempt_count"] == 2


def test_concurrent_retry_writes_one_event(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_att_race")
    barrier = threading.Barrier(2)
    results: list[bool] = []
    errors: list[str] = []
    lock = threading.Lock()

    def retry() -> None:
        try:
            barrier.wait(timeout=5)
            result = engine.schedule_retry(
                "task_att_race", attempt=1, error="transient"
            )
            with lock:
                results.append(result)
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            with lock:
                errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=retry) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert errors == []
    assert results == [True, True]
    retrying = [
        event
        for event in durable_store.events_page("task_att_race", limit=1000)
        if event["type"] == "task.retrying"
    ]
    assert len(retrying) == 1
    assert durable_store.get_task("task_att_race")["attempt_count"] == 1
    assert engine.state("task_att_race") is DurableState.RETRY_WAIT


def test_begin_tool_rejects_regression_and_skipped_attempts(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_att_tool")
    assert engine.begin_tool(
        "task_att_tool", attempt=1, tool_name="search", args={"q": 1}
    )["execute"] is True
    assert durable_store.get_task("task_att_tool")["attempt_count"] == 1

    with pytest.raises(DurableError) as caught:
        engine.begin_tool(
            "task_att_tool", attempt=0, tool_name="search", args={"q": 2}
        )
    assert caught.value.code == "ATTEMPT_REGRESSION"

    with pytest.raises(DurableError) as caught:
        engine.begin_tool(
            "task_att_tool", attempt=3, tool_name="search", args={"q": 3}
        )
    assert caught.value.code == "ATTEMPT_GAP"
    assert durable_store.get_task("task_att_tool")["attempt_count"] == 1


def test_process_crash_preserves_attempt_and_blocks_old_attempts(scratch: Path):
    db_dir = scratch / "attempt-crash-db"
    workspace = scratch / "attempt-crash-ws"
    workspace.mkdir(parents=True, exist_ok=True)
    child = r"""
import os, sys
from runtime.sidecar.store import Store
from runtime.harness.durable import DurableTaskEngine, DurableState

store = Store(sys.argv[1])
project = store.add_project("crash", sys.argv[2])
engine = DurableTaskEngine(store, worker_id="doomed")
engine.register(project["project_id"], "crash", task_id="task_att_crash")
engine.transition("task_att_crash", DurableState.QUEUED)
engine.transition("task_att_crash", DurableState.RUNNING)
store.add_run("task_att_crash", 1, "probe", sys.argv[2], state="running")
first = engine.begin_tool("task_att_crash", attempt=1, tool_name="search", args={"q": 1})
engine.finish_tool(
    "task_att_crash", first["invocation"]["invocation_id"], status="failed", error="x"
)
engine.begin_tool("task_att_crash", attempt=2, tool_name="http.post", args={"url": "u"})
os._exit(23)
"""
    env = dict(os.environ)
    source_root = Path(__import__("runtime").__file__).resolve().parents[1]
    env["PYTHONPATH"] = (
        f"{source_root};{source_root / 'packages' / 'contracts' / 'python'}"
    )
    completed = subprocess.run(
        [sys.executable, "-c", child, str(db_dir), str(workspace)],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 23, completed.stderr

    store = Store(db_dir)
    try:
        engine = DurableTaskEngine(store, worker_id="recovery")
        assert int(store.get_task("task_att_crash")["attempt_count"]) == 2
        assert engine.recover(force=True)[0]["ok"] is True
        plan = engine.resume("task_att_crash", worker_id="recovery")
        assert plan.next_attempt == 3
        assert int(store.get_task("task_att_crash")["attempt_count"]) == 2

        with pytest.raises(DurableError) as caught:
            engine.begin_tool(
                "task_att_crash", attempt=1, tool_name="search", args={"q": 1}
            )
        assert caught.value.code == "ATTEMPT_REGRESSION"
        with pytest.raises(DurableError) as caught:
            engine.schedule_retry("task_att_crash", attempt=1, error="stale")
        assert caught.value.code == "ATTEMPT_REGRESSION"

        assert engine.begin_tool(
            "task_att_crash", attempt=3, tool_name="search", args={"q": 2}
        )["execute"] is True
        assert int(store.get_task("task_att_crash")["attempt_count"]) == 3
    finally:
        store.close()

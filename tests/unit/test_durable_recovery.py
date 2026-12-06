"""P3.4: lease locking, stale detection, crash recovery and resume entry."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from runtime.harness.durable import (
    DurableError,
    DurableState,
    DurableTaskEngine,
)
from runtime.sidecar.store import Store


def _running_task(
    engine: DurableTaskEngine,
    store: Store,
    project: dict[str, Any],
    task_id: str,
    *,
    checkpoint: bool = False,
) -> dict[str, Any]:
    engine.register(project["project_id"], "recovery task", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    run = store.add_run(task_id, 1, "probe", "cwd", state="running")
    if checkpoint:
        engine.write_checkpoint(
            task_id,
            run_id=run["run_id"],
            attempt=1,
            payload={"completed_step": 2},
        )
    return run


def test_concurrent_acquire_has_exactly_one_winner(
    durable_store: Store, durable_project: dict[str, Any]
):
    engine_a = DurableTaskEngine(durable_store, worker_id="worker-a")
    engine_b = DurableTaskEngine(durable_store, worker_id="worker-b")
    engine_a.register(durable_project["project_id"], "lease", task_id="task_lease")
    engine_a.transition("task_lease", DurableState.QUEUED)

    barrier = threading.Barrier(2)
    outcomes: dict[str, bool] = {}
    lock = threading.Lock()

    def worker(name: str, engine: DurableTaskEngine) -> None:
        barrier.wait(timeout=5)
        result = engine.acquire("task_lease", ttl_s=30)
        with lock:
            outcomes[name] = result

    threads = [
        threading.Thread(target=worker, args=("a", engine_a)),
        threading.Thread(target=worker, args=("b", engine_b)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert sorted(outcomes.values()) == [False, True]
    owner = engine_a.lease_owner("task_lease")
    assert owner in {"worker-a", "worker-b"}
    assert engine_a.release("task_lease", worker_id=owner) is True
    assert engine_b.acquire("task_lease", ttl_s=30) is True


def test_heartbeat_requires_the_lease_owner(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "heartbeat", task_id="task_heartbeat")
    engine.transition("task_heartbeat", DurableState.QUEUED)
    # The first transition claims the task for this engine's worker.
    assert engine.heartbeat("task_heartbeat", ttl_s=60) is True
    assert engine.heartbeat("task_heartbeat", worker_id="owner-2", ttl_s=60) is False
    assert engine.release("task_heartbeat", worker_id="owner-2") is False
    assert engine.release("task_heartbeat") is True

    assert engine.acquire("task_heartbeat", worker_id="owner-1", ttl_s=30) is True
    token = engine.lease_token("task_heartbeat")
    assert token is not None
    assert engine.heartbeat("task_heartbeat", worker_id="owner-1", fencing_token=token) is True
    assert engine.heartbeat("task_heartbeat", worker_id="owner-2", fencing_token=token) is False


def test_terminal_task_cannot_be_leased(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "terminal", task_id="task_lease_terminal")
    engine.transition("task_lease_terminal", DurableState.CANCELLED)
    assert engine.acquire("task_lease_terminal") is False


def test_recover_marks_runs_and_pending_tools_without_reexecution(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running_task(engine, durable_store, durable_project, "task_crash")
    invocation = engine.begin_tool(
        "task_crash",
        run_id=run["run_id"],
        attempt=1,
        tool_name="search",
        args={"q": "x"},
    )
    engine.record_effect(
        "task_crash",
        effect_key="http:side-effect",
        provider="http",
        status="pending",
        evidence={"request_id": "r-1"},
    )

    results = engine.recover(force=True)

    assert results == [
        {"task_id": "task_crash", "state": "INTERRUPTED", "ok": True}
    ]
    assert engine.state("task_crash") is DurableState.INTERRUPTED
    assert durable_store.get_task("task_crash")["state"] == "interrupted"
    assert durable_store.get_run(run["run_id"])["state"] == "interrupted"
    assert engine.tool_status(
        "task_crash", attempt=1, tool_name="search", args={"q": "x"}
    ) == "unknown"
    assert engine.begin_tool(
        "task_crash", attempt=1, tool_name="search", args={"q": "x"}
    )["execute"] is False
    assert engine.list_effects("task_crash")[0]["status"] == "unknown"


def test_recover_skips_a_live_lease_unless_forced(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_live")
    engine.acquire("task_live", worker_id="live", ttl_s=60)
    assert engine.recover(force=False) == []
    assert engine.state("task_live") is DurableState.RUNNING
    assert engine.recover(force=True)
    assert engine.state("task_live") is DurableState.INTERRUPTED


def test_resume_uses_checkpoint_but_does_not_retry_an_unknown_tool(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running_task(
        engine, durable_store, durable_project, "task_resume_safe", checkpoint=True
    )
    invocation = engine.begin_tool(
        "task_resume_safe",
        run_id=run["run_id"],
        attempt=1,
        tool_name="http.post",
        args={"url": "u"},
    )
    engine.recover(force=True)

    plan = engine.resume("task_resume_safe", worker_id="resumer")
    assert plan.state is DurableState.QUEUED
    assert plan.checkpoint is not None
    assert plan.checkpoint.payload["completed_step"] == 2
    assert plan.events_after_checkpoint
    assert engine.begin_tool(
        "task_resume_safe", attempt=1, tool_name="http.post", args={"url": "u"}
    )["execute"] is False
    assert engine.begin_tool(
        "task_resume_safe", attempt=2, tool_name="http.post", args={"url": "u"}
    )["execute"] is False
    blocked = engine.begin_tool(
        "task_resume_safe", attempt=2, tool_name="http.post", args={"url": "u"}
    )
    assert blocked["blocked_reason"] == "RECONCILIATION_REQUIRED"
    assert engine.tool_status(
        "task_resume_safe", attempt=1, tool_name="http.post", args={"url": "u"}
    ) == "unknown"
    engine.reconcile_tool(
        "task_resume_safe",
        invocation["invocation"]["invocation_id"],
        status="failed",
        error="provider confirms the request was never accepted",
        evidence={"provider_status": 0, "operator": "audit"},
    )
    assert engine.begin_tool(
        "task_resume_safe", attempt=2, tool_name="http.post", args={"url": "u"}
    )["execute"] is True
    assert engine.lease_owner("task_resume_safe") == "resumer"
    assert invocation["invocation"]["status"] == "pending"


def test_resume_refuses_wrong_state_and_held_lease(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "pending", task_id="task_resume_bad")
    with pytest.raises(DurableError) as caught:
        engine.resume("task_resume_bad")
    assert caught.value.code == "RESUME_NOT_ALLOWED"

    _running_task(engine, durable_store, durable_project, "task_resume_lease")
    engine.recover(force=True)
    engine.acquire("task_resume_lease", worker_id="other", ttl_s=60)
    with pytest.raises(DurableError) as caught:
        engine.resume("task_resume_lease", worker_id="mine")
    assert caught.value.code == "LEASE_HELD"


def test_recovery_failure_is_isolated_per_task(
    engine: DurableTaskEngine,
    durable_store: Store,
    durable_project: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
):
    _running_task(engine, durable_store, durable_project, "task_good")
    _running_task(engine, durable_store, durable_project, "task_bad")
    original = engine._append_event_tx

    def fail_bad(conn: Any, task_id: str, event_type: str, payload: dict[str, Any], **kwargs: Any) -> int:
        if task_id == "task_bad":
            raise RuntimeError("injected recovery failure")
        return original(conn, task_id, event_type, payload, **kwargs)

    monkeypatch.setattr(engine, "_append_event_tx", fail_bad)
    results = engine.recover(force=True)
    by_task = {row["task_id"]: row for row in results}

    assert by_task["task_good"]["ok"] is True
    assert by_task["task_bad"]["ok"] is False
    assert "injected recovery failure" in by_task["task_bad"]["error"]
    assert engine.state("task_good") is DurableState.INTERRUPTED
    assert engine.state("task_bad") is DurableState.RUNNING


def test_stale_detection_uses_expired_or_old_leases(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_stale")
    now = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
    old = (now - timedelta(minutes=10)).isoformat()
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE tasks SET lease_owner = NULL, lease_expires_at = NULL, updated_at = ? "
            "WHERE task_id = ?",
            (old, "task_stale"),
        )
    stale = engine.stale_tasks(stale_after_s=300, now=now)
    assert [row["task_id"] for row in stale] == ["task_stale"]

    fresh = (now - timedelta(seconds=5)).isoformat()
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE tasks SET updated_at = ? WHERE task_id = ?", (fresh, "task_stale")
        )
    assert engine.stale_tasks(stale_after_s=300, now=now) == []


def test_legacy_running_task_without_durable_state_is_recoverable(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    task = durable_store.add_task(
        durable_project["project_id"], "pre-P3 task", task_id="task_legacy_running"
    )
    run = durable_store.add_run(task["task_id"], 1, "probe", "cwd", state="running")
    durable_store.set_task_state(task["task_id"], "running")

    results = engine.recover(force=True)
    assert results[0]["ok"] is True
    assert engine.state("task_legacy_running") is DurableState.INTERRUPTED
    assert durable_store.get_run(run["run_id"])["state"] == "interrupted"

"""P3.3: task/tool/effect idempotency and safe retry semantics."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from runtime.harness.durable import (
    DurableError,
    DurableState,
    DurableTaskEngine,
    RetryPolicy,
)
from runtime.sidecar.store import Store


def _running_task(
    engine: DurableTaskEngine,
    store: Store,
    project: dict[str, Any],
    task_id: str,
) -> None:
    engine.register(project["project_id"], "idempotency task", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    store.add_run(task_id, 1, "probe", "cwd", state="running")


def test_same_idempotency_key_and_request_returns_original_task(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    first = engine.register(
        durable_project["project_id"],
        "deduplicated",
        task_id="task_idem_1",
        idempotency_key="request-1",
        request={"prompt": "same"},
    )
    second = engine.register(
        durable_project["project_id"],
        "deduplicated",
        task_id="task_idem_2",
        idempotency_key="request-1",
        request={"prompt": "same"},
    )

    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["task"]["task_id"] == "task_idem_1"
    assert len(durable_store.list_tasks(durable_project["project_id"])) == 1
    assert [
        event["type"]
        for event in durable_store.events_page("task_idem_1")
    ] == ["task.created"]


def test_same_key_different_request_is_a_conflict(
    engine: DurableTaskEngine, durable_project: dict[str, Any]
):
    engine.register(
        durable_project["project_id"],
        "original",
        task_id="task_idem_conflict",
        idempotency_key="request-conflict",
        request={"prompt": "one"},
    )
    with pytest.raises(DurableError) as caught:
        engine.register(
            durable_project["project_id"],
            "different",
            task_id="task_idem_conflict_2",
            idempotency_key="request-conflict",
            request={"prompt": "two"},
        )
    assert caught.value.code == "IDEMPOTENCY_CONFLICT"
    assert caught.value.task_id == "task_idem_conflict"


def test_concurrent_duplicate_registration_creates_one_task(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    barrier = threading.Barrier(4)
    outcomes: list[bool] = []
    failures: list[str] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait(timeout=5)
        try:
            result = engine.register(
                durable_project["project_id"],
                "concurrent",
                idempotency_key="concurrent-key",
                request={"prompt": "same"},
            )
            with lock:
                outcomes.append(bool(result["duplicate"]))
        except Exception as exc:  # noqa: BLE001 - reported through failures
            with lock:
                failures.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert failures == []
    assert sorted(outcomes) == [False, True, True, True]
    assert len(durable_store.list_tasks(durable_project["project_id"])) == 1


def test_same_task_id_without_key_is_idempotent(
    engine: DurableTaskEngine, durable_project: dict[str, Any]
):
    first = engine.register(
        durable_project["project_id"], "stable id", task_id="task_stable"
    )
    second = engine.register(
        durable_project["project_id"], "stable id", task_id="task_stable"
    )
    assert first["duplicate"] is False
    assert second["duplicate"] is True


def test_tool_invocation_is_deduplicated_and_success_is_immutable(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_tool")
    args = {"query": "graph neural networks", "limit": 5}
    first = engine.begin_tool(
        "task_tool", run_id=durable_store.runs_for_task("task_tool")[0]["run_id"],
        attempt=1, tool_name="literature.search", args=args
    )
    second = engine.begin_tool(
        "task_tool", attempt=1, tool_name="literature.search", args=args
    )
    assert first["execute"] is True
    assert first["invocation"]["status"] == "pending"
    assert second["execute"] is False
    assert second["deduplicated"] is True
    assert second["invocation"]["invocation_id"] == first["invocation"]["invocation_id"]

    done = engine.finish_tool(
        "task_tool",
        first["invocation"]["invocation_id"],
        status="succeeded",
        result={"doi": "10.1/x"},
    )
    assert done["status"] == "succeeded"
    assert engine.begin_tool(
        "task_tool", attempt=1, tool_name="literature.search", args=args
    )["execute"] is False
    again = engine.finish_tool(
        "task_tool",
        first["invocation"]["invocation_id"],
        status="succeeded",
        result={"doi": "10.1/x"},
    )
    assert again["result_hash"] == done["result_hash"]
    with pytest.raises(DurableError) as caught:
        engine.finish_tool(
            "task_tool",
            first["invocation"]["invocation_id"],
            status="succeeded",
            result={"doi": "10.1/y"},
        )
    assert caught.value.code == "INVOCATION_IMMUTABLE"


def test_failed_tool_may_retry_but_crash_unknown_may_not(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_tool_crash")
    first = engine.begin_tool(
        "task_tool_crash", attempt=1, tool_name="http.post", args={"url": "u"}
    )
    engine.finish_tool(
        "task_tool_crash",
        first["invocation"]["invocation_id"],
        status="failed",
        error="connection refused before send",
    )
    assert engine.begin_tool(
        "task_tool_crash", attempt=1, tool_name="http.post", args={"url": "u"}
    )["execute"] is True

    pending = engine.begin_tool(
        "task_tool_crash", attempt=1, tool_name="http.post", args={"url": "v"}
    )
    engine.recover(force=True)
    assert engine.tool_status(
        "task_tool_crash", attempt=1, tool_name="http.post", args={"url": "v"}
    ) == "unknown"
    assert engine.begin_tool(
        "task_tool_crash", attempt=1, tool_name="http.post", args={"url": "v"}
    )["execute"] is False

    engine.reconcile_tool(
        "task_tool_crash",
        pending["invocation"]["invocation_id"],
        status="failed",
        error="provider says the request was rejected",
        evidence={"provider_status": 422},
    )
    # Reconciliation is an observed fact and is allowed while interrupted, but
    # execution is not: the task must be resumed into a new attempt first.
    assert engine.begin_tool(
        "task_tool_crash", attempt=1, tool_name="http.post", args={"url": "v"}
    )["execute"] is False
    engine.resume("task_tool_crash", worker_id="retry-worker")
    assert engine.begin_tool(
        "task_tool_crash", attempt=2, tool_name="http.post", args={"url": "v"}
    )["execute"] is True


def test_external_effects_are_recorded_and_committed_is_immutable(
    engine: DurableTaskEngine, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "effect", task_id="task_effect")
    first = engine.record_effect(
        "task_effect",
        effect_key="email:message-1",
        provider="smtp",
        status="unknown",
        evidence={"provider_request_id": "abc"},
    )
    second = engine.record_effect(
        "task_effect", effect_key="email:message-1", status="pending"
    )
    assert second["effect_id"] == first["effect_id"]
    assert second["status"] == "unknown"

    committed = engine.reconcile_effect(
        "task_effect",
        "email:message-1",
        status="committed",
        evidence={"message_id": "m-1"},
    )
    assert committed["status"] == "committed"
    again = engine.reconcile_effect(
        "task_effect",
        "email:message-1",
        status="committed",
        evidence={"message_id": "rewritten"},
    )
    assert again["evidence"] == committed["evidence"]
    with pytest.raises(DurableError) as caught:
        engine.reconcile_effect("task_effect", "email:message-1", status="failed")
    assert caught.value.code == "EFFECT_IMMUTABLE"
    assert len(engine.list_effects("task_effect")) == 1


def test_retry_policy_is_bounded_and_due_retries_are_explicit(
    durable_store: Store, durable_project: dict[str, Any]
):
    now = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
    engine = DurableTaskEngine(
        durable_store,
        retry_policy=RetryPolicy(max_attempts=2, base_delay_s=2, max_delay_s=10),
        clock=lambda: now,
    )
    _running_task(engine, durable_store, durable_project, "task_retry")
    assert engine.schedule_retry("task_retry", attempt=1, error="temporary") is True
    assert engine.state("task_retry") is DurableState.RETRY_WAIT
    assert engine.due_retries(now=now + timedelta(seconds=1)) == []
    due = engine.due_retries(now=now + timedelta(seconds=3))
    assert [row["task_id"] for row in due] == ["task_retry"]

    assert engine.schedule_retry("task_retry", attempt=2, error="fatal") is False
    assert engine.state("task_retry") is DurableState.FAILED


def test_terminal_task_refuses_new_tool_or_effect(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_done")
    engine.transition("task_done", DurableState.SUCCEEDED)
    with pytest.raises(DurableError) as caught:
        engine.begin_tool("task_done", attempt=1, tool_name="search", args={"q": "late"})
    assert caught.value.code == "TASK_TERMINAL"
    with pytest.raises(DurableError) as caught:
        engine.record_effect("task_done", effect_key="late", status="pending")
    assert caught.value.code == "TASK_TERMINAL"

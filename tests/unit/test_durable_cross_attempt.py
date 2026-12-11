"""P3.1 F-02: external side effects stay fenced across attempts and workers."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from runtime.harness.durable import DurableError, DurableState, DurableTaskEngine
from runtime.sidecar.store import Store


def _running(
    engine: DurableTaskEngine, store: Store, project: dict[str, Any], task_id: str
) -> dict[str, Any]:
    engine.register(project["project_id"], "cross attempt", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    return store.add_run(task_id, 1, "probe", "cwd", state="running")


def test_unknown_tool_blocks_the_next_attempt_until_reconciled(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running(engine, durable_store, durable_project, "task_xtool")
    first = engine.begin_tool(
        "task_xtool",
        run_id=run["run_id"],
        attempt=1,
        tool_name="http.post",
        args={"url": "https://example.invalid/charge"},
    )
    assert first["execute"] is True
    engine.recover(force=True)
    engine.resume("task_xtool", worker_id="resumer")

    blocked = engine.begin_tool(
        "task_xtool", attempt=2, tool_name="http.post", args={"url": "https://example.invalid/charge"}
    )
    assert blocked["execute"] is False
    assert blocked["blocked_reason"] == "RECONCILIATION_REQUIRED"
    assert blocked["invocation"]["invocation_id"] == first["invocation"]["invocation_id"]
    assert len(engine.list_tool_invocations("task_xtool")) == 1

    engine.reconcile_tool(
        "task_xtool",
        first["invocation"]["invocation_id"],
        status="failed",
        error="provider rejected the request before accepting it",
        evidence={"provider_status": 422, "provider_request_id": "req-1"},
        actor="auditor@example",
    )
    retry = engine.begin_tool(
        "task_xtool", attempt=2, tool_name="http.post", args={"url": "https://example.invalid/charge"}
    )
    assert retry["execute"] is True
    assert retry["invocation"]["attempt"] == 2
    rows = engine.list_tool_invocations("task_xtool")
    assert [row["status"] for row in rows] == ["failed", "pending"]


def test_unknown_effect_blocks_new_side_effects_across_resume(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_xeffect")
    first = engine.record_effect(
        "task_xeffect",
        effect_key="smtp:message-1",
        provider="smtp",
        status="unknown",
        evidence={"provider_request_id": "req-1"},
    )
    engine.recover(force=True)
    engine.resume("task_xeffect", worker_id="resumer")

    with pytest.raises(DurableError) as caught:
        engine.record_effect(
            "task_xeffect",
            effect_key="smtp:message-2",
            provider="smtp",
            status="pending",
        )
    assert caught.value.code == "RECONCILIATION_REQUIRED"
    assert [row["effect_key"] for row in engine.list_effects("task_xeffect")] == [
        "smtp:message-1"
    ]

    resolved = engine.reconcile_effect(
        "task_xeffect",
        "smtp:message-1",
        status="committed",
        evidence={"message_id": "m-1"},
        actor="auditor@example",
    )
    assert resolved["status"] == "committed"
    second = engine.record_effect(
        "task_xeffect",
        effect_key="smtp:message-2",
        provider="smtp",
        status="pending",
    )
    assert second["status"] == "pending"
    assert second["effect_id"] != first["effect_id"]

    reconciled = [
        event
        for event in durable_store.events_page("task_xeffect", limit=1000)
        if event["type"] == "effect.reconciled"
    ]
    assert reconciled[-1]["payload"]["evidence"]["actor"] == "auditor@example"


def test_non_idempotent_failed_tool_requires_operator_evidence(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_xnonidem")
    first = engine.begin_tool(
        "task_xnonidem",
        attempt=1,
        tool_name="bank.transfer",
        args={"amount": 10},
        idempotent=False,
    )
    engine.finish_tool(
        "task_xnonidem",
        first["invocation"]["invocation_id"],
        status="failed",
        error="connection reset before provider ack",
    )

    blocked = engine.begin_tool(
        "task_xnonidem",
        attempt=2,
        tool_name="bank.transfer",
        args={"amount": 10},
        idempotent=False,
    )
    assert blocked["execute"] is False
    assert blocked["blocked_reason"] == "NON_IDEMPOTENT_RETRY_REQUIRES_EVIDENCE"

    without_evidence = engine.begin_tool(
        "task_xnonidem",
        attempt=2,
        tool_name="bank.transfer",
        args={"amount": 10},
        idempotent=False,
        allow_non_idempotent_retry=True,
    )
    assert without_evidence["execute"] is False

    authorized = engine.begin_tool(
        "task_xnonidem",
        attempt=2,
        tool_name="bank.transfer",
        args={"amount": 10},
        idempotent=False,
        allow_non_idempotent_retry=True,
        retry_evidence={"operator": "auditor@example", "ticket": "OPS-17"},
    )
    assert authorized["execute"] is True
    types = [
        event["type"]
        for event in durable_store.events_page("task_xnonidem", limit=1000)
    ]
    assert "tool.retry_authorized" in types


def test_reconciliation_requires_evidence_and_a_terminal_resolution(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_xevidence")
    tool = engine.begin_tool(
        "task_xevidence", attempt=1, tool_name="search", args={"q": "x"}
    )
    with pytest.raises(DurableError) as caught:
        engine.reconcile_tool(
            "task_xevidence",
            tool["invocation"]["invocation_id"],
            status="failed",
            evidence={},
        )
    assert caught.value.code == "RECONCILIATION_EVIDENCE_REQUIRED"

    with pytest.raises(DurableError) as caught:
        engine.reconcile_tool(
            "task_xevidence",
            tool["invocation"]["invocation_id"],
            status="pending",
            evidence={"x": 1},
        )
    assert caught.value.code == "INVALID_TOOL_STATUS"

    engine.record_effect(
        "task_xevidence", effect_key="http:1", provider="http", status="unknown"
    )
    with pytest.raises(DurableError) as caught:
        engine.reconcile_effect(
            "task_xevidence", "http:1", status="unknown", evidence={"x": 1}
        )
    assert caught.value.code == "INVALID_EFFECT_STATUS"


def test_local_commit_failure_leaves_the_tool_pending_then_unknown(
    engine: DurableTaskEngine,
    durable_store: Store,
    durable_project: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
):
    _running(engine, durable_store, durable_project, "task_xcommit")
    tool = engine.begin_tool(
        "task_xcommit", attempt=1, tool_name="http.post", args={"url": "u"}
    )

    def fail(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("local commit failed after the remote call")

    monkeypatch.setattr(engine, "_append_event_tx", fail)
    with pytest.raises(RuntimeError, match="local commit failed"):
        engine.finish_tool(
            "task_xcommit",
            tool["invocation"]["invocation_id"],
            status="succeeded",
            result={"ok": True},
        )
    monkeypatch.undo()

    assert engine.tool_status(
        "task_xcommit", attempt=1, tool_name="http.post", args={"url": "u"}
    ) == "pending"
    engine.recover(force=True)
    assert engine.tool_status(
        "task_xcommit", attempt=1, tool_name="http.post", args={"url": "u"}
    ) == "unknown"


def test_concurrent_attempt_two_cannot_bypass_unknown_guard(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_xrace")
    engine.begin_tool(
        "task_xrace", attempt=1, tool_name="http.post", args={"url": "u"}
    )
    engine.recover(force=True)
    engine.resume("task_xrace", worker_id="resumer")

    barrier = threading.Barrier(4)
    outcomes: list[bool] = []
    errors: list[str] = []
    lock = threading.Lock()

    def attempt() -> None:
        try:
            barrier.wait(timeout=5)
            result = engine.begin_tool(
                "task_xrace", attempt=2, tool_name="http.post", args={"url": "u"}
            )
            with lock:
                outcomes.append(bool(result["execute"]))
        except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
            with lock:
                errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=attempt) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert errors == []
    assert outcomes == [False, False, False, False]
    assert len(engine.list_tool_invocations("task_xrace")) == 1


def test_same_effect_key_is_not_duplicated_by_attempt(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running(engine, durable_store, durable_project, "task_xkey")
    first = engine.record_effect(
        "task_xkey", effect_key="stable-key", provider="http", status="pending"
    )
    engine.recover(force=True)
    engine.resume("task_xkey", worker_id="resumer")
    second = engine.record_effect(
        "task_xkey", effect_key="stable-key", provider="http", status="committed"
    )
    assert second["effect_id"] == first["effect_id"]
    # Recovery converted the unresolved pending effect to unknown. Re-recording
    # the same stable key returns that row; it must not silently reopen it.
    assert second["status"] == "unknown"
    assert len(engine.list_effects("task_xkey")) == 1

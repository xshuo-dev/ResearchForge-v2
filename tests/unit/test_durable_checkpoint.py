"""P3.2: versioned checkpoints, integrity, redaction and resume inputs."""

from __future__ import annotations

from typing import Any

import pytest

from runtime.harness.durable import (
    CHECKPOINT_MAX_BYTES,
    DurableError,
    DurableState,
    DurableTaskEngine,
    IllegalDurableTransition,
)
from runtime.sidecar.store import Store


def _running_task(
    engine: DurableTaskEngine,
    store: Store,
    project: dict[str, Any],
    task_id: str = "task_cp",
) -> dict[str, Any]:
    engine.register(project["project_id"], "checkpoint task", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    return store.add_run(task_id, 1, "probe", "cwd", state="running")


def test_checkpoint_is_versioned_and_associated_with_run_attempt_and_seq(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running_task(engine, durable_store, durable_project)
    seq_before = durable_store.last_seq("task_cp")

    first = engine.write_checkpoint(
        "task_cp",
        run_id=run["run_id"],
        attempt=1,
        payload={"stage": "outline", "offset": 3},
    )
    second = engine.write_checkpoint(
        "task_cp",
        run_id=run["run_id"],
        attempt=1,
        payload={"stage": "draft", "offset": 9},
    )

    assert first.version == 1
    assert second.version == 2
    # A checkpoint's event_seq is its *own* task.checkpointed event, written in
    # the same transaction. It may never point at older history.
    assert first.event_seq == seq_before + 1
    assert second.event_seq == seq_before + 2
    assert first.run_id == run["run_id"]
    assert first.attempt == 1
    assert engine.verify_checkpoint(first) is True
    assert engine.verify_checkpoint(second) is True
    assert [item.version for item in engine.list_checkpoints("task_cp")] == [1, 2]
    assert engine.latest_checkpoint("task_cp").checkpoint_id == second.checkpoint_id

    task = durable_store.get_task("task_cp")
    assert task["checkpoint_id"] == second.checkpoint_id
    assert task["attempt_count"] == 1
    checkpoint_events = [
        event
        for event in durable_store.events_page("task_cp")
        if event["type"] == "task.checkpointed"
    ]
    assert [event["payload"]["version"] for event in checkpoint_events] == [1, 2]
    assert checkpoint_events[0]["seq"] == first.event_seq


def test_payload_redaction_keeps_token_counters(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running_task(engine, durable_store, durable_project, "task_redact")
    checkpoint = engine.write_checkpoint(
        "task_redact",
        run_id=run["run_id"],
        attempt=1,
        payload={
            "api_key": "sk-secret",
            "authorization": "Bearer secret",
            "nested": {"client_secret": "secret", "accessToken": "secret", "value": 3},
            "prompt_tokens": 17,
            "completion_tokens": 5,
            "stage": "draft",
        },
    )

    assert checkpoint.payload["api_key"] == "[redacted]"
    assert checkpoint.payload["authorization"] == "[redacted]"
    assert checkpoint.payload["nested"]["client_secret"] == "[redacted]"
    assert checkpoint.payload["nested"]["accessToken"] == "[redacted]"
    assert checkpoint.payload["nested"]["value"] == 3
    assert checkpoint.payload["prompt_tokens"] == 17
    assert checkpoint.payload["completion_tokens"] == 5
    assert checkpoint.payload["stage"] == "draft"


def test_corrupt_checkpoint_is_quarantined_not_trusted(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running_task(engine, durable_store, durable_project, "task_corrupt")
    checkpoint = engine.write_checkpoint(
        "task_corrupt",
        run_id=run["run_id"],
        attempt=1,
        payload={"stage": "verified"},
    )
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE task_checkpoints SET payload = ? WHERE checkpoint_id = ?",
            ('{"stage":"tampered"}', checkpoint.checkpoint_id),
        )

    assert engine.latest_checkpoint("task_corrupt") is None
    stored = engine.get_checkpoint(checkpoint.checkpoint_id)
    assert stored is not None and stored.valid is False
    assert engine.verify_checkpoint(stored) is False
    assert any(
        event["type"] == "runtime.log"
        and "integrity" in str(event["payload"].get("message", ""))
        for event in durable_store.events_page("task_corrupt")
    )


def test_oversized_checkpoint_is_refused_before_any_write(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_large")
    with pytest.raises(DurableError) as caught:
        engine.write_checkpoint(
            "task_large",
            attempt=1,
            payload={"blob": "x" * (CHECKPOINT_MAX_BYTES + 1)},
        )
    assert caught.value.code == "CHECKPOINT_TOO_LARGE"
    assert engine.list_checkpoints("task_large") == []


@pytest.mark.parametrize("event_seq", [-1, 10_000])
def test_checkpoint_event_sequence_must_be_in_recorded_range(
    engine: DurableTaskEngine,
    durable_store: Store,
    durable_project: dict[str, Any],
    event_seq: int,
):
    _running_task(engine, durable_store, durable_project, f"task_seq_{event_seq}")
    with pytest.raises(DurableError) as caught:
        engine.write_checkpoint(
            f"task_seq_{event_seq}", attempt=1, event_seq=event_seq
        )
    assert caught.value.code == "CHECKPOINT_SEQ_INVALID"


def test_checkpoint_rejects_unknown_run_and_attempt_regression(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running_task(engine, durable_store, durable_project, "task_attempt")
    with pytest.raises(DurableError) as caught:
        engine.write_checkpoint("task_attempt", run_id="run_missing", attempt=1)
    assert caught.value.code == "RUN_UNKNOWN"

    engine.write_checkpoint("task_attempt", run_id=run["run_id"], attempt=1)
    engine.write_checkpoint("task_attempt", run_id=run["run_id"], attempt=2)
    with pytest.raises(DurableError) as caught:
        engine.write_checkpoint("task_attempt", run_id=run["run_id"], attempt=1)
    assert caught.value.code == "CHECKPOINT_ATTEMPT_REGRESSION"


def test_checkpoint_requires_a_legal_source_state(
    engine: DurableTaskEngine, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "pending", task_id="task_pending_cp")
    with pytest.raises(IllegalDurableTransition):
        engine.write_checkpoint("task_pending_cp", payload={"stage": "too early"})


def test_checkpoint_and_event_rollback_together(
    engine: DurableTaskEngine,
    durable_store: Store,
    durable_project: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
):
    _running_task(engine, durable_store, durable_project, "task_cp_atomic")

    def fail(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("event store unavailable")

    monkeypatch.setattr(engine, "_append_event_tx", fail)
    with pytest.raises(RuntimeError, match="event store unavailable"):
        engine.write_checkpoint("task_cp_atomic", attempt=1, payload={"stage": "atomic"})

    assert engine.list_checkpoints("task_cp_atomic") == []
    assert durable_store.get_task("task_cp_atomic")["checkpoint_id"] is None
    assert engine.state("task_cp_atomic") is DurableState.RUNNING


def test_resume_plan_uses_latest_checkpoint_and_event_tail(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _running_task(engine, durable_store, durable_project, "task_resume_plan")
    checkpoint = engine.write_checkpoint(
        "task_resume_plan",
        run_id=run["run_id"],
        attempt=1,
        payload={"stage": "draft"},
    )
    engine.transition(
        "task_resume_plan", DurableState.RUNNING, reason="continue after checkpoint"
    )

    plan = engine.resume_plan("task_resume_plan")
    assert plan.checkpoint is not None
    assert plan.checkpoint.checkpoint_id == checkpoint.checkpoint_id
    assert plan.state is DurableState.RUNNING
    assert [event["seq"] for event in plan.events_after_checkpoint] == [
        checkpoint.event_seq + 1
    ]
    assert plan.events_after_checkpoint[0]["type"] == "task.started"
    assert plan.next_attempt == 2

"""P3.1 F-04: checkpoint/state/event consistency and safe repair."""

from __future__ import annotations

from typing import Any

import pytest

from runtime.harness.durable import (
    DurableError,
    DurableState,
    DurableTaskEngine,
)
from runtime.sidecar.store import Store


def _running(
    engine: DurableTaskEngine, store: Store, project: dict[str, Any], task_id: str
) -> dict[str, Any]:
    engine.register(project["project_id"], "checkpoint", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    return store.add_run(task_id, 1, "probe", "cwd", state="running")


def test_checkpointed_cannot_be_a_label_without_a_row(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    engine.register(durable_project["project_id"], "phantom", task_id="task_cp_phantom")
    engine.transition("task_cp_phantom", DurableState.QUEUED)
    engine.transition("task_cp_phantom", DurableState.RUNNING)
    with pytest.raises(DurableError) as caught:
        engine.transition("task_cp_phantom", DurableState.CHECKPOINTED)
    assert caught.value.code == "CHECKPOINT_REQUIRED"
    assert engine.state("task_cp_phantom") is DurableState.RUNNING
    assert durable_store.get_task("task_cp_phantom")["checkpoint_id"] is None
    assert engine.list_checkpoints("task_cp_phantom") == []


def test_checkpoint_event_seq_must_be_its_own_new_event(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    _running(engine, durable_store, durable_project, "task_cp_seq")
    last = durable_store.last_seq("task_cp_seq")
    with pytest.raises(DurableError) as caught:
        engine.write_checkpoint(
            "task_cp_seq", attempt=1, event_seq=last, payload={"stage": "old"}
        )
    assert caught.value.code == "CHECKPOINT_SEQ_INVALID"
    assert engine.list_checkpoints("task_cp_seq") == []
    assert engine.state("task_cp_seq") is DurableState.RUNNING


def test_corrupt_newest_checkpoint_repairs_pointer_to_previous_valid(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    run = _running(engine, durable_store, durable_project, "task_cp_repair")
    first = engine.write_checkpoint(
        "task_cp_repair", run_id=run["run_id"], attempt=1, payload={"stage": "one"}
    )
    engine.transition("task_cp_repair", DurableState.RUNNING)
    second = engine.write_checkpoint(
        "task_cp_repair", run_id=run["run_id"], attempt=1, payload={"stage": "two"}
    )
    assert durable_store.get_task("task_cp_repair")["checkpoint_id"] == second.checkpoint_id

    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE task_checkpoints SET payload = ? WHERE checkpoint_id = ?",
            ('{"stage":"tampered"}', second.checkpoint_id),
        )

    assert engine.latest_checkpoint("task_cp_repair").checkpoint_id == first.checkpoint_id
    task = durable_store.get_task("task_cp_repair")
    assert task["checkpoint_id"] == first.checkpoint_id
    assert engine.verify_state_consistency("task_cp_repair")["ok"] is True
    assert engine.get_checkpoint(second.checkpoint_id).valid is False


def test_corrupt_only_checkpoint_nulls_the_pointer_and_blocks_resume(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    run = _running(engine, durable_store, durable_project, "task_cp_broken")
    checkpoint = engine.write_checkpoint(
        "task_cp_broken", run_id=run["run_id"], attempt=1, payload={"stage": "one"}
    )
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE task_checkpoints SET durable_state = 'FAILED' WHERE checkpoint_id = ?",
            (checkpoint.checkpoint_id,),
        )

    assert engine.latest_checkpoint("task_cp_broken") is None
    assert durable_store.get_task("task_cp_broken")["checkpoint_id"] is None
    report = engine.verify_state_consistency("task_cp_broken")
    assert report["ok"] is False
    assert report["checkpoint_ok"] is False
    with pytest.raises(DurableError) as caught:
        engine.resume_plan("task_cp_broken")
    assert caught.value.code == "CHECKPOINT_MISSING"


def test_checkpoint_and_event_roll_back_together(
    engine: DurableTaskEngine,
    durable_project: dict[str, Any],
    durable_store: Store,
    monkeypatch: pytest.MonkeyPatch,
):
    _running(engine, durable_store, durable_project, "task_cp_atomic")
    before = durable_store.event_count("task_cp_atomic")

    def fail(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("event store unavailable")

    monkeypatch.setattr(engine, "_append_event_tx", fail)
    with pytest.raises(RuntimeError, match="event store unavailable"):
        engine.write_checkpoint(
            "task_cp_atomic", attempt=1, payload={"stage": "atomic"}
        )
    assert engine.list_checkpoints("task_cp_atomic") == []
    assert durable_store.get_task("task_cp_atomic")["checkpoint_id"] is None
    assert engine.state("task_cp_atomic") is DurableState.RUNNING
    assert durable_store.event_count("task_cp_atomic") == before


def test_tampered_checkpoint_event_invalidates_the_binding(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    run = _running(engine, durable_store, durable_project, "task_cp_event")
    checkpoint = engine.write_checkpoint(
        "task_cp_event", run_id=run["run_id"], attempt=1, payload={"stage": "one"}
    )
    assert engine.verify_checkpoint(checkpoint) is True

    with durable_store.conn:
        durable_store.conn.execute("DROP TRIGGER IF EXISTS events_no_update")
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE events SET payload = ? WHERE task_id = ? AND seq = ?",
            (
                '{"checkpoint_id":"ckpt_other","durable_state":"CHECKPOINTED"}',
                "task_cp_event",
                checkpoint.event_seq,
            ),
        )
    assert engine.verify_checkpoint(checkpoint) is False
    assert engine.latest_checkpoint("task_cp_event") is None
    assert durable_store.get_task("task_cp_event")["checkpoint_id"] is None


def test_consistency_flags_a_pointer_to_a_missing_checkpoint(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    run = _running(engine, durable_store, durable_project, "task_cp_pointer")
    checkpoint = engine.write_checkpoint(
        "task_cp_pointer", run_id=run["run_id"], attempt=1, payload={"stage": "one"}
    )
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE tasks SET checkpoint_id = 'ckpt_missing' WHERE task_id = ?",
            ("task_cp_pointer",),
        )
    report = engine.verify_state_consistency("task_cp_pointer")
    assert report["ok"] is False
    assert report["checkpoint_ok"] is False

    plan = engine.resume_plan("task_cp_pointer")
    assert plan.checkpoint is not None
    assert plan.checkpoint.checkpoint_id == checkpoint.checkpoint_id
    assert durable_store.get_task("task_cp_pointer")["checkpoint_id"] == checkpoint.checkpoint_id


def test_checkpoint_attempt_cannot_skip_or_regress(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    run = _running(engine, durable_store, durable_project, "task_cp_attempt")
    with pytest.raises(DurableError) as caught:
        engine.write_checkpoint(
            "task_cp_attempt", run_id=run["run_id"], attempt=3, payload={"x": 1}
        )
    assert caught.value.code == "ATTEMPT_GAP"
    assert engine.list_checkpoints("task_cp_attempt") == []

    engine.write_checkpoint(
        "task_cp_attempt", run_id=run["run_id"], attempt=1, payload={"x": 1}
    )
    with pytest.raises(DurableError) as caught:
        engine.write_checkpoint(
            "task_cp_attempt", run_id=run["run_id"], attempt=0, payload={"x": 0}
        )
    assert caught.value.code == "CHECKPOINT_ATTEMPT_REGRESSION"


def test_checkpoint_cannot_be_repointed_at_another_event(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    run = _running(engine, durable_store, durable_project, "task_cp_digest")
    first = engine.write_checkpoint(
        "task_cp_digest", run_id=run["run_id"], attempt=1, payload={"stage": "one"}
    )
    engine.transition("task_cp_digest", DurableState.RUNNING)
    second = engine.write_checkpoint(
        "task_cp_digest", run_id=run["run_id"], attempt=1, payload={"stage": "two"}
    )
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE task_checkpoints SET event_seq = ?, event_id = ?, event_hash = ? "
            "WHERE checkpoint_id = ?",
            (
                first.event_seq,
                first.event_id,
                first.event_hash,
                second.checkpoint_id,
            ),
        )
    stored = engine.get_checkpoint(second.checkpoint_id)
    assert stored is not None
    assert engine.verify_checkpoint(stored) is False

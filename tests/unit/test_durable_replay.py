"""P3.5: event ordering, integrity, replay and state reconstruction."""

from __future__ import annotations

from typing import Any

import pytest

from runtime.harness.durable import DurableState, DurableTaskEngine
from runtime.sidecar.store import Store


def _task_with_checkpoint(
    engine: DurableTaskEngine,
    store: Store,
    project: dict[str, Any],
    task_id: str = "task_replay",
) -> dict[str, Any]:
    engine.register(project["project_id"], "replay", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    run = store.add_run(task_id, 1, "probe", "cwd", state="running")
    engine.write_checkpoint(
        task_id,
        run_id=run["run_id"],
        attempt=1,
        payload={"completed_step": 1},
    )
    return run


def test_event_sequence_is_monotonic_and_gapless_through_the_engine(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _task_with_checkpoint(engine, durable_store, durable_project, "task_seq")
    engine.transition("task_seq", DurableState.RUNNING)
    engine.transition("task_seq", DurableState.SUCCEEDED)

    events = durable_store.events_page("task_seq", limit=1000)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    report = engine.verify_event_integrity("task_seq")
    assert report["ok"] is True
    assert report["gaps"] == []
    assert report["duplicates"] == []
    assert report["count"] == report["max_seq"]


def test_event_integrity_detects_gaps_and_cross_run_duplicates(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _task_with_checkpoint(engine, durable_store, durable_project, "task_integrity")
    # Simulate an out-of-band editor that defeated the append-only triggers.
    # The integrity report must still detect the damage.
    with durable_store.conn:
        durable_store.conn.execute("DROP TRIGGER IF EXISTS events_no_delete")
        durable_store.conn.execute("DROP TRIGGER IF EXISTS events_no_update")
    with durable_store.conn:
        durable_store.conn.execute(
            "DELETE FROM events WHERE task_id = ? AND seq = 2", ("task_integrity",)
        )
    report = engine.verify_event_integrity("task_integrity")
    assert report["ok"] is False
    assert report["gaps"] == [2]

    with durable_store.conn:
        durable_store.conn.execute("DROP INDEX IF EXISTS idx_events_task_seq")
    with durable_store.conn:
        durable_store.conn.execute(
            "INSERT INTO events (task_id, run_id, seq, at, type, payload) "
            "VALUES (?, 'other-run', 1, '2026-11-27T00:00:00+00:00', "
            "'runtime.log', '{}')",
            ("task_integrity",),
        )
    report = engine.verify_event_integrity("task_integrity")
    assert 1 in report["duplicates"]


def test_checkpoint_tail_replay_reconstructs_each_state(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    run = _task_with_checkpoint(
        engine, durable_store, durable_project, "task_rebuild"
    )
    # seq 4 is the checkpoint event, seq 5 moves back to RUNNING.
    engine.transition("task_rebuild", DurableState.RUNNING)
    engine.transition("task_rebuild", DurableState.SUCCEEDED)

    assert engine.rebuild_state("task_rebuild", after_seq=1) is DurableState.PENDING
    assert engine.rebuild_state("task_rebuild", after_seq=3) is DurableState.RUNNING
    assert engine.rebuild_state("task_rebuild", after_seq=4) is DurableState.CHECKPOINTED
    assert engine.rebuild_state("task_rebuild") is DurableState.SUCCEEDED
    assert engine.verify_state_consistency("task_rebuild")["ok"] is True
    assert run["run_id"]


def test_replay_after_checkpoint_excludes_already_applied_events(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _task_with_checkpoint(engine, durable_store, durable_project, "task_tail")
    checkpoint = engine.latest_checkpoint("task_tail")
    assert checkpoint is not None
    engine.transition("task_tail", DurableState.RUNNING)
    tail = engine.replay("task_tail", after_seq=checkpoint.event_seq)
    assert [event["seq"] for event in tail] == [checkpoint.event_seq + 1]
    assert tail[0]["type"] == "task.started"


def test_duplicate_event_write_is_idempotent_only_for_identical_content(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    # Start from a bare task row: ``register`` already writes task.created at
    # seq 1, and this test is specifically about the event append contract.
    durable_store.add_task(
        durable_project["project_id"], "dup", task_id="task_dup_event"
    )
    event = {
        "task_id": "task_dup_event",
        "run_id": "",
        "seq": 1,
        "type": "task.created",
        "payload": {"first": True},
    }
    durable_store.append_events([event])
    # Same semantic event: a no-op, not a rewrite and not a second row.
    assert durable_store.append_events([event]) == 0
    rows = durable_store.events_page("task_dup_event")
    assert len(rows) == 1
    assert rows[0]["payload"] == {"first": True}
    with pytest.raises(Exception) as caught:
        durable_store.append_events([{**event, "payload": {"first": False}}])
    assert "EVENT_IMMUTABLE" in str(caught.value)
    rows = durable_store.events_page("task_dup_event")
    assert rows[0]["payload"] == {"first": True}
    assert engine.verify_event_integrity("task_dup_event")["ok"] is True


def test_consistency_check_detects_manual_state_drift(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "drift", task_id="task_drift")
    engine.transition("task_drift", DurableState.QUEUED)
    engine.transition("task_drift", DurableState.RUNNING)
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE tasks SET durable_state = 'FAILED', state = 'failed' WHERE task_id = ?",
            ("task_drift",),
        )
    report = engine.verify_state_consistency("task_drift")
    assert report["ok"] is False
    assert report["recorded"] == "FAILED"
    assert report["rebuilt"] == "RUNNING"


def test_legacy_task_without_events_falls_back_to_recorded_state(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    task = durable_store.add_task(
        durable_project["project_id"], "legacy", task_id="task_legacy"
    )
    durable_store.set_task_state(task["task_id"], "running")
    assert engine.state("task_legacy") is DurableState.RUNNING
    assert engine.rebuild_state("task_legacy") is DurableState.RUNNING
    assert engine.verify_state_consistency("task_legacy")["ok"] is True

"""P3.1: durable state machine, terminal guards and transactional transitions."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from runtime.harness.durable import (
    DURABLE_ALLOWED,
    LEGACY_STATE,
    TERMINAL_DURABLE,
    DurableError,
    DurableState,
    DurableTaskEngine,
    IllegalDurableTransition,
)
from runtime.sidecar.store import Store


def _register(engine: DurableTaskEngine, project: dict[str, Any], task_id: str) -> None:
    engine.register(project["project_id"], f"task {task_id}", task_id=task_id)


def test_register_starts_pending_with_created_event(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    _register(engine, durable_project, "task_state_1")

    task = durable_store.get_task("task_state_1")
    assert engine.state("task_state_1") is DurableState.PENDING
    assert task["state"] == "created"
    assert task["attempt_count"] == 0
    events = durable_store.events_page("task_state_1")
    assert [event["type"] for event in events] == ["task.created"]
    assert events[0]["payload"]["durable_state"] == "PENDING"


def test_complete_transition_matrix(
    engine: DurableTaskEngine, durable_project: dict[str, Any], durable_store: Store
):
    """Every declared legal edge is accepted; every other pair is refused."""
    index = 0
    for source in DurableState:
        for target in DurableState:
            index += 1
            task_id = f"task_matrix_{index}"
            _register(engine, durable_project, task_id)
            with durable_store.conn:
                durable_store.conn.execute(
                    "UPDATE tasks SET durable_state = ?, state = ? WHERE task_id = ?",
                    (source.value, LEGACY_STATE[source], task_id),
                )
            if target is DurableState.CHECKPOINTED:
                # A state label alone is a phantom checkpoint. CHECKPOINTED is
                # reachable only through write_checkpoint(), for every source.
                with pytest.raises(DurableError) as caught:
                    engine.transition(task_id, target)
                assert caught.value.code == "CHECKPOINT_REQUIRED"
                assert engine.state(task_id) is source
                continue
            legal = target in DURABLE_ALLOWED[source]
            if legal:
                assert engine.transition(task_id, target) is target
                assert engine.state(task_id) is target
                assert durable_store.get_task(task_id)["state"] == LEGACY_STATE[target]
            else:
                with pytest.raises(IllegalDurableTransition) as caught:
                    engine.transition(task_id, target)
                assert caught.value.code == "ILLEGAL_TRANSITION"
                assert engine.state(task_id) is source


def test_terminal_set_is_exactly_success_failure_and_cancellation():
    assert TERMINAL_DURABLE == {
        DurableState.SUCCEEDED,
        DurableState.FAILED,
        DurableState.CANCELLED,
    }
    assert DurableState.INTERRUPTED not in TERMINAL_DURABLE


def test_completed_task_cannot_be_rewritten(
    engine: DurableTaskEngine, durable_project: dict[str, Any]
):
    _register(engine, durable_project, "task_terminal")
    engine.transition("task_terminal", DurableState.QUEUED)
    engine.transition("task_terminal", DurableState.RUNNING)
    engine.transition("task_terminal", DurableState.SUCCEEDED)

    for target in (DurableState.FAILED, DurableState.RUNNING, DurableState.CANCELLED):
        with pytest.raises(IllegalDurableTransition):
            engine.transition("task_terminal", target)
    assert engine.state("task_terminal") is DurableState.SUCCEEDED


def test_interrupted_is_a_recovery_entry_not_a_terminal(
    engine: DurableTaskEngine, durable_project: dict[str, Any]
):
    _register(engine, durable_project, "task_interrupt")
    engine.transition("task_interrupt", DurableState.QUEUED)
    engine.transition("task_interrupt", DurableState.RUNNING)
    engine.transition("task_interrupt", DurableState.INTERRUPTED, reason="crash")
    assert engine.state("task_interrupt") is DurableState.INTERRUPTED

    engine.transition("task_interrupt", DurableState.QUEUED, reason="resume")
    assert engine.state("task_interrupt") is DurableState.QUEUED


def test_transition_and_event_rollback_together(
    engine: DurableTaskEngine,
    durable_project: dict[str, Any],
    durable_store: Store,
    monkeypatch: pytest.MonkeyPatch,
):
    _register(engine, durable_project, "task_atomic")
    before = durable_store.event_count("task_atomic")

    def fail(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("event store unavailable")

    monkeypatch.setattr(engine, "_append_event_tx", fail)
    with pytest.raises(RuntimeError, match="event store unavailable"):
        engine.transition("task_atomic", DurableState.QUEUED)

    assert engine.state("task_atomic") is DurableState.PENDING
    assert durable_store.get_task("task_atomic")["state"] == "created"
    assert durable_store.event_count("task_atomic") == before


def test_registration_and_idempotency_rollback_on_event_failure(
    engine: DurableTaskEngine,
    durable_project: dict[str, Any],
    durable_store: Store,
    monkeypatch: pytest.MonkeyPatch,
):
    def fail(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("event store unavailable")

    monkeypatch.setattr(engine, "_append_event_tx", fail)
    with pytest.raises(RuntimeError, match="event store unavailable"):
        engine.register(
            durable_project["project_id"],
            "atomic registration",
            task_id="task_register_atomic",
            idempotency_key="key-atomic",
        )
    with pytest.raises(Exception):
        durable_store.get_task("task_register_atomic")
    assert (
        durable_store.conn.execute(
            "SELECT COUNT(*) AS n FROM task_idempotency WHERE idempotency_key = 'key-atomic'"
        ).fetchone()["n"]
        == 0
    )


def test_concurrent_terminal_transitions_have_one_winner(
    engine: DurableTaskEngine, durable_project: dict[str, Any]
):
    _register(engine, durable_project, "task_race")
    engine.transition("task_race", DurableState.QUEUED)
    engine.transition("task_race", DurableState.RUNNING)

    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    lock = threading.Lock()

    def worker(target: DurableState) -> None:
        barrier.wait(timeout=5)
        try:
            engine.transition("task_race", target)
            result = target.value
        except DurableError as exc:
            result = exc.code
        with lock:
            outcomes.append(result)

    threads = [
        threading.Thread(target=worker, args=(DurableState.SUCCEEDED,)),
        threading.Thread(target=worker, args=(DurableState.FAILED,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert sorted(outcomes) in (
        ["ILLEGAL_TRANSITION", "SUCCEEDED"],
        ["FAILED", "ILLEGAL_TRANSITION"],
    )
    assert engine.state("task_race") in {DurableState.SUCCEEDED, DurableState.FAILED}

"""RC11.7 Durable Task Engine stability validation.

Covers crash recovery, checkpoint/event tamper injection, multi-worker lease
contention, idempotency and external-effect reconciliation on a real SQLite
store. Exactly-once is never claimed; unknown effect outcomes are reconciled,
not blindly replayed.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest

from runtime.harness.durable import (
    DurableError,
    DurableState,
    DurableTaskEngine,
)
from runtime.sidecar.store import Store


def _running_task(engine: DurableTaskEngine, project: dict[str, Any], task_id: str):
    engine.register(project["project_id"], "stability", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)


def _drop_guards(store: Store) -> None:
    """Simulate an out-of-band editor that disabled the immutability triggers."""
    with store.conn:
        store.conn.execute("DROP TRIGGER IF EXISTS events_no_update")
        store.conn.execute("DROP TRIGGER IF EXISTS events_no_delete")


def test_multiple_workers_contention_has_single_lease_holder(
    durable_store: Store, durable_project: dict[str, Any]
):
    store = durable_store
    store.add_task(durable_project["project_id"], "claim", task_id="task_cont")
    engines = [DurableTaskEngine(store, worker_id=f"w{i}") for i in range(6)]
    barrier = threading.Barrier(6)
    outcomes: list[tuple[str, bool]] = []
    lock = threading.Lock()

    def claim(engine: DurableTaskEngine) -> None:
        barrier.wait(timeout=5)
        won = engine.acquire("task_cont", ttl_s=60)
        with lock:
            outcomes.append((engine.worker_id, won))

    threads = [threading.Thread(target=claim, args=(e,)) for e in engines]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert sum(1 for _, won in outcomes if won) == 1
    assert sum(1 for _, won in outcomes if not won) == 5


def test_crash_recovery_resumes_from_checkpoint(
    durable_store: Store, durable_project: dict[str, Any]
):
    """A worker that 'died' mid-flight is recovered by a new engine, resuming
    from the last verified checkpoint without re-executing committed effects."""
    store = durable_store
    task_id = "task_crash"
    engine_a = DurableTaskEngine(store, worker_id="w-dead")
    _running_task(engine_a, durable_project, task_id)
    run = store.add_run(task_id, 1, "probe", "cwd", state="running")
    engine_a.write_checkpoint(
        task_id, run_id=run["run_id"], attempt=1, payload={"step": 3}
    )

    recovered = DurableTaskEngine(store, worker_id="w-monitor").recover(force=True)
    assert any(item["task_id"] == task_id for item in recovered)

    # A fresh engine resumes from the verified checkpoint.
    engine_b = DurableTaskEngine(store, worker_id="w-new")
    assert engine_b.acquire(task_id, ttl_s=30) is True
    cp = engine_b.latest_checkpoint(task_id)
    assert cp is not None and cp.payload == {"step": 3}


def test_tampered_event_is_detected(durable_store: Store, durable_project: dict[str, Any]):
    store = durable_store
    task_id = "task_tamper"
    engine = DurableTaskEngine(store, worker_id="w")
    _running_task(engine, durable_project, task_id)
    engine.record_effect(task_id, effect_key="eff-x", status="pending")

    assert engine.verify_event_integrity(task_id)["ok"] is True

    # Break the hash chain by editing an event out-of-band (guards dropped).
    _drop_guards(store)
    store.conn.execute(
        "UPDATE events SET payload = ? WHERE task_id = ? AND seq = (SELECT MIN(seq) FROM events WHERE task_id = ?)",
        ("{}", task_id, task_id),
    )
    store.conn.commit()

    after = engine.verify_event_integrity(task_id)
    assert after["ok"] is False


def test_corrupted_checkpoint_is_not_trusted(durable_store: Store, durable_project: dict[str, Any]):
    store = durable_store
    task_id = "task_cp_corrupt"
    engine = DurableTaskEngine(store, worker_id="w")
    _running_task(engine, durable_project, task_id)
    run = store.add_run(task_id, 1, "probe", "cwd", state="running")
    engine.write_checkpoint(task_id, run_id=run["run_id"], attempt=1, payload={"ok": 1})

    cp = engine.latest_checkpoint(task_id)
    assert cp is not None and engine.verify_checkpoint(cp) is True

    # Overwrite the stored digest so the checkpoint no longer verifies.
    store.conn.execute(
        "UPDATE task_checkpoints SET sha256 = 'deadbeef' WHERE checkpoint_id = ?",
        (cp.checkpoint_id,),
    )
    store.conn.commit()
    assert engine.latest_checkpoint(task_id) is None


def test_idempotent_registration_creates_one_task(durable_store: Store, durable_project: dict[str, Any]):
    store = durable_store
    engine_a = DurableTaskEngine(store, worker_id="w-a")
    engine_b = DurableTaskEngine(store, worker_id="w-b")
    first = engine_a.register(
        durable_project["project_id"], "idem", idempotency_key="dup-key"
    )
    second = engine_b.register(
        durable_project["project_id"], "idem", idempotency_key="dup-key"
    )
    assert first["task"]["task_id"] == second["task"]["task_id"]
    assert second["duplicate"] is True
    row = store.conn.execute(
        "SELECT COUNT(*) AS c FROM task_idempotency WHERE project_id = ? AND idempotency_key = ?",
        (durable_project["project_id"], "dup-key"),
    ).fetchone()
    assert int(row["c"]) == 1


def test_unknown_effect_is_reconciled_not_replayed(durable_store: Store, durable_project: dict[str, Any]):
    store = durable_store
    task_id = "task_effect"
    engine = DurableTaskEngine(store, worker_id="w")
    _running_task(engine, durable_project, task_id)
    run = store.add_run(task_id, 1, "probe", "cwd", state="running")
    engine.begin_tool(task_id, run_id=run["run_id"], attempt=1, tool_name="send", args={"u": 1})
    engine.record_effect(task_id, effect_key="send-email", provider="http", status="pending")
    engine.write_checkpoint(task_id, run_id=run["run_id"], attempt=1, payload={"step": 1})

    # The worker died before the effect resolved; recovery marks it unknown.
    engine.recover(force=True)
    assert engine.list_effects(task_id)[0]["status"] == "unknown"
    assert engine.tool_status(task_id, attempt=1, tool_name="send", args={"u": 1}) == "unknown"

    # Resume must NOT blindly replay: the unknown tool is blocked for reconciliation.
    resumer = DurableTaskEngine(store, worker_id="w2")
    plan = resumer.resume(task_id, worker_id="w2")
    assert plan.checkpoint is not None and plan.checkpoint.payload == {"step": 1}
    assert plan.state is DurableState.QUEUED
    blocked = resumer.begin_tool(task_id, attempt=1, tool_name="send", args={"u": 1})
    assert blocked["execute"] is False
    assert blocked["blocked_reason"] == "RECONCILIATION_REQUIRED"


def test_illegal_state_transition_is_rejected(durable_store: Store, durable_project: dict[str, Any]):
    engine = DurableTaskEngine(durable_store, worker_id="w")
    engine.register(durable_project["project_id"], "illegal", task_id="task_illegal")
    with pytest.raises(DurableError):
        engine.transition("task_illegal", DurableState.SUCCEEDED)

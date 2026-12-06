"""P3.1 F-01: append-only events, hash chain, tamper detection and replay."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from runtime.harness.durable import DurableState, DurableTaskEngine
from runtime.sidecar.store import Store, StoreError


def _running_task(
    engine: DurableTaskEngine,
    store: Store,
    project: dict[str, Any],
    task_id: str,
) -> dict[str, Any]:
    engine.register(project["project_id"], "event integrity", task_id=task_id)
    engine.transition(task_id, DurableState.QUEUED)
    engine.transition(task_id, DurableState.RUNNING)
    return store.add_run(task_id, 1, "probe", "cwd", state="running")


def _drop_guards(store: Store) -> None:
    """Simulate an out-of-band editor that disabled the database triggers."""
    with store.conn:
        store.conn.execute("DROP TRIGGER IF EXISTS events_no_update")
        store.conn.execute("DROP TRIGGER IF EXISTS events_no_delete")


def test_identical_retry_is_a_noop_and_conflict_is_immutable(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "dup", task_id="task_ev_dup")
    rows = durable_store.events_page("task_ev_dup")
    assert len(rows) == 1
    original = rows[0]

    payload = {
        "task_id": "task_ev_dup",
        "run_id": original["run_id"],
        "seq": 1,
        "type": original["type"],
        "payload": original["payload"],
        "raw_event_type": original["source"]["raw_event_type"],
    }
    assert durable_store.append_events([payload]) == 0
    assert len(durable_store.events_page("task_ev_dup")) == 1

    conflict = {**payload, "payload": {**original["payload"], "rewritten": True}}
    with pytest.raises(StoreError) as caught:
        durable_store.append_events([conflict])
    assert "EVENT_IMMUTABLE" in str(caught.value)

    after = durable_store.events_page("task_ev_dup")[0]
    assert after["payload"] == original["payload"]
    assert after["event_id"] == original["event_id"]
    assert after["content_hash"] == original["content_hash"]
    assert engine.verify_event_integrity("task_ev_dup")["ok"] is True


def test_raw_update_and_delete_are_blocked_by_database_triggers(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_ev_guard")
    before = durable_store.events_page("task_ev_guard")

    with pytest.raises(sqlite3.IntegrityError) as caught:
        with durable_store.conn:
            durable_store.conn.execute(
                "UPDATE events SET payload = '{}' WHERE task_id = ? AND seq = 2",
                ("task_ev_guard",),
            )
    assert "EVENT_IMMUTABLE" in str(caught.value)

    with pytest.raises(sqlite3.IntegrityError) as caught:
        with durable_store.conn:
            durable_store.conn.execute(
                "DELETE FROM events WHERE task_id = ? AND seq = 2",
                ("task_ev_guard",),
            )
    assert "EVENT_IMMUTABLE" in str(caught.value)
    assert durable_store.events_page("task_ev_guard") == before


def test_out_of_band_payload_tamper_is_detected(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_ev_tamper")
    assert engine.verify_event_integrity("task_ev_tamper")["ok"] is True

    _drop_guards(durable_store)
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE events SET payload = ? WHERE task_id = ? AND seq = 2",
            ('{"durable_state":"QUEUED","rewritten":true}', "task_ev_tamper"),
        )
    report = engine.verify_event_integrity("task_ev_tamper")
    assert report["ok"] is False
    assert report["tampered"] == [2]
    # The row's own digest no longer matches. Its neighbours still point at the
    # stored hash of that row, so the *linkage* remains intact.
    assert report["chain_breaks"] == []


def test_deleting_the_last_event_breaks_the_recorded_head(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_ev_head")
    _drop_guards(durable_store)
    with durable_store.conn:
        durable_store.conn.execute(
            "DELETE FROM events WHERE task_id = ? AND seq = 3", ("task_ev_head",)
        )
    report = engine.verify_event_integrity("task_ev_head")
    assert report["ok"] is False
    assert report["head_ok"] is False
    assert report["gaps"] == []


def test_gap_fill_and_future_sequence_are_rejected(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_ev_gap")
    _drop_guards(durable_store)
    with durable_store.conn:
        durable_store.conn.execute(
            "DELETE FROM events WHERE task_id = ? AND seq = 2", ("task_ev_gap",)
        )

    with pytest.raises(StoreError) as caught:
        durable_store.append_events(
            [
                {
                    "task_id": "task_ev_gap",
                    "seq": 2,
                    "type": "runtime.log",
                    "payload": {"backfill": True},
                }
            ]
        )
    assert "EVENT_SEQ_CONFLICT" in str(caught.value)

    fresh = durable_store.add_task(
        durable_project["project_id"], "fresh", task_id="task_ev_future"
    )
    assert fresh["task_id"] == "task_ev_future"
    with pytest.raises(StoreError) as caught:
        durable_store.append_events(
            [
                {
                    "task_id": "task_ev_future",
                    "seq": 2,
                    "type": "runtime.log",
                    "payload": {},
                }
            ]
        )
    assert "EVENT_SEQ_GAP" in str(caught.value)

    report = engine.verify_event_integrity("task_ev_gap")
    assert report["gaps"] == [2]
    assert report["ok"] is False


def test_event_ids_are_unique(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_ev_id")
    first = durable_store.events_page("task_ev_id")[0]
    with pytest.raises(sqlite3.IntegrityError):
        with durable_store.conn:
            durable_store.conn.execute(
                "INSERT INTO events (task_id, run_id, seq, at, type, payload, event_id) "
                "VALUES (?, '', 99, ?, 'runtime.log', '{}', ?)",
                ("task_ev_id", "2026-11-27T00:00:00+00:00", first["event_id"]),
            )


def test_event_seq_unique_index_is_enforced_at_the_database_level(
    durable_store: Store,
):
    # ``CREATE UNIQUE INDEX IF NOT EXISTS`` is a silent no-op when an index with
    # the same name already exists. Migration 2 created ``idx_events_task_seq``
    # as a plain non-unique index, so v23 must recreate it explicitly; otherwise
    # ``(task_id, seq)`` is not actually unique at the database level.
    rows = durable_store.conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_events_task_seq'"
    ).fetchall()
    assert rows and "UNIQUE" in rows[0][0]

    with pytest.raises(sqlite3.IntegrityError):
        with durable_store.conn:
            durable_store.conn.execute(
                "INSERT INTO events (task_id, run_id, seq, at, type, payload) "
                "VALUES ('seq_idx_task', 'r1', 1, '2026-11-27T00:00:00+00:00', 'runtime.log', '{}')"
            )
            durable_store.conn.execute(
                "INSERT INTO events (task_id, run_id, seq, at, type, payload) "
                "VALUES ('seq_idx_task', 'r2', 1, '2026-11-27T00:00:00+00:00', 'runtime.log', '{}')"
            )


def test_concurrent_appends_stay_contiguous_and_chain_valid(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    engine.register(durable_project["project_id"], "concurrent", task_id="task_ev_many")
    errors: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(8)

    def writer(index: int) -> None:
        try:
            barrier.wait(timeout=5)
            for n in range(5):
                durable_store.append_events(
                    [
                        {
                            "task_id": "task_ev_many",
                            "run_id": f"run-{index}",
                            "type": "runtime.log",
                            "payload": {"writer": index, "n": n},
                        }
                    ]
                )
        except Exception as exc:  # noqa: BLE001 - reported below
            with lock:
                errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    events = durable_store.events_page("task_ev_many", limit=1000)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert len({event["event_id"] for event in events}) == len(events)
    report = engine.verify_event_integrity("task_ev_many")
    assert report["ok"] is True
    assert report["duplicates"] == []


def test_tampered_state_event_is_caught_by_state_consistency(
    engine: DurableTaskEngine, durable_store: Store, durable_project: dict[str, Any]
):
    _running_task(engine, durable_store, durable_project, "task_ev_state")
    _drop_guards(durable_store)
    with durable_store.conn:
        durable_store.conn.execute(
            "UPDATE events SET payload = ? WHERE task_id = ? AND seq = 3",
            ('{"durable_state":"FAILED","from":"QUEUED","rewritten":true}', "task_ev_state"),
        )
    report = engine.verify_state_consistency("task_ev_state")
    assert report["ok"] is False
    assert report["recorded"] == "RUNNING"
    assert report["rebuilt"] == "FAILED"


def test_integrity_survives_reopen(scratch: Path):
    directory = scratch / "reopen-db"
    store = Store(directory)
    try:
        project = store.add_project("reopen", str(scratch / "reopen-ws"))
        engine = DurableTaskEngine(store, worker_id="reopen-worker")
        engine.register(project["project_id"], "reopen", task_id="task_reopen")
        engine.transition("task_reopen", DurableState.QUEUED)
    finally:
        store.close()

    reopened = Store(directory)
    try:
        engine = DurableTaskEngine(reopened, worker_id="reopen-worker-2")
        report = engine.verify_event_integrity("task_reopen")
        assert report["ok"] is True
        assert report["count"] == 2
        assert report["head_ok"] is True
    finally:
        reopened.close()

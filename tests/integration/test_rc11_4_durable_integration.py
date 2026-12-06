"""RC11.4 integration: durable engine migration and real database operations.

Covers the RC11.4 acceptance scenarios on the **main line** baseline (v22 -> v23):

* v22 -> v23 migration succeeds and is idempotent on repeat;
* pre-existing v22 data (tasks, events) is preserved;
* v23 rollback returns the schema to v22 and restores the prior baseline;
* event-log immutability is enforced by the database, not by convention;
* the durable engine persists checkpoints/idempotency/tool/effect rows and
  verifies the hash chain on real SQLite rows;
* recovery replays from a real verified checkpoint.

No static JSON is used; every assertion reads real database rows.
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Any

import pytest

from runtime.harness.durable import DurableState, DurableTaskEngine
from runtime.sidecar.store import SCHEMA_VERSION, Store, StoreError, _now


def _tables(store: Store) -> set[str]:
    return {
        str(row["name"])
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _columns(store: Store, table: str) -> set[str]:
    return {str(row["name"]) for row in store.conn.execute(f"PRAGMA table_info({table})")}


def _insert_legacy_project(store: Store) -> dict[str, Any]:
    """Seed a project using only the columns present in the current schema.

    ``Store.add_project`` now writes the full (v24) column set, so it cannot run
    against an intentionally-rewound v22 database. This helper inserts only the
    columns that exist at the schema level under test, so the v22 -> v23
    preservation scenario can seed real legacy rows without coupling to a
    particular column count.
    """
    cols = ["name", "root", "archived", "created_at", "updated_at"]
    present = {
        str(row["name"])
        for row in store.conn.execute("PRAGMA table_info(projects)")
    }
    cols = [c for c in cols if c in present]
    placeholders = ", ".join("?" for _ in cols)
    col_sql = ", ".join(cols)
    project_id = f"prj_legacy{uuid.uuid4().hex[:8]}"
    now = _now()
    values = [project_id]
    for c in cols:
        if c in ("created_at", "updated_at"):
            values.append(now)
        elif c == "name":
            values.append("legacy")
        elif c == "root":
            values.append("/tmp/legacy-ws")
        else:
            values.append(0)
    with store.conn:
        store.conn.execute(
            f"INSERT INTO projects (project_id, {col_sql}) VALUES (?, {placeholders})",
            values,
        )
    return {"project_id": project_id}


P3_TABLES = {
    "task_checkpoints",
    "task_idempotency",
    "tool_invocations",
    "external_effects",
    "event_heads",
    "schema_migration_meta",
}

#: The version that introduced the P3 durable tables. The build may legitimately
#: be newer than this (additive migrations after v23), so tests assert "at least
#: the durable baseline" and "migrate() lands on the current build version" rather
#: than hard-coding 23, while every P3/data/immutability assertion stays intact.
DURABLE_VERSION = 23


@pytest.fixture()
def store(scratch: Path) -> Store:
    s = Store(scratch / "v23.db")
    try:
        yield s
    finally:
        s.close()


def test_schema_is_v23_with_p3_tables(store: Store) -> None:
    assert SCHEMA_VERSION >= DURABLE_VERSION
    assert store.schema_version == SCHEMA_VERSION
    assert P3_TABLES <= _tables(store)
    assert {"backup_runs", "tasks", "events"} <= _tables(store)


def test_v22_to_v23_migration_preserves_existing_rows(store: Store) -> None:
    # Seed a v22 database and real rows before the v23 step runs.
    assert store.migrate(to=22) == 22
    project = _insert_legacy_project(store)
    task = store.add_task(project["project_id"], "legacy task", task_id="task_legacy")
    run = store.add_run(task["task_id"], 1, "cmd", "cwd", state="running")
    store.append_events(
        [
            {
                "task_id": task["task_id"],
                "run_id": run["run_id"],
                "type": "task.created",
                "payload": {"legacy": True},
            }
        ]
    )
    assert "task_checkpoints" not in _tables(store)

    # Apply v23 and confirm the pre-existing data is intact.
    assert store.migrate() == SCHEMA_VERSION
    assert P3_TABLES <= _tables(store)
    assert store.get_task("task_legacy")["task_id"] == "task_legacy"
    assert store.get_run(run["run_id"])["run_id"] == run["run_id"]
    rows = store.events_page("task_legacy")
    assert len(rows) == 1
    assert rows[0]["payload"] == {"legacy": True}


def test_repeat_migration_is_idempotent(store: Store) -> None:
    assert store.migrate() == SCHEMA_VERSION
    before = sorted(_tables(store))
    # Opening/migrating again must not change the schema or drop anything.
    assert store.migrate() == SCHEMA_VERSION
    assert sorted(_tables(store)) == before


def test_v23_rollback_returns_to_v22_and_drops_p3(store: Store) -> None:
    assert store.migrate() == SCHEMA_VERSION
    assert P3_TABLES <= _tables(store)
    assert "durable_state" in _columns(store, "tasks")
    assert store.migrate(to=22) == 22
    assert not (P3_TABLES & _tables(store))
    assert "durable_state" not in _columns(store, "tasks")
    # The v22 baseline is restored and still usable.
    assert store.schema_version == 22


def test_v23_rollback_and_reapply_preserves_data(store: Store) -> None:
    assert store.migrate() == SCHEMA_VERSION
    project = store.add_project("keep", "/tmp/keep-ws")
    task = store.add_task(project["project_id"], "keep task", task_id="task_keep")
    assert store.migrate(to=22) == 22
    assert store.migrate() == SCHEMA_VERSION
    assert store.get_task("task_keep")["task_id"] == "task_keep"
    assert P3_TABLES <= _tables(store)


def test_event_log_is_immutable_by_database_trigger(store: Store) -> None:
    project = store.add_project("immut", "/tmp/immut-ws")
    task = store.add_task(project["project_id"], "t", task_id="task_immut")
    run = store.add_run(task["task_id"], 1, "c", "cwd", state="running")
    store.append_events(
        [{"task_id": task["task_id"], "run_id": run["run_id"], "type": "a", "payload": {}}]
    )
    row = store.conn.execute(
        "SELECT rowid FROM events WHERE task_id = ? AND seq = 1", (task["task_id"],)
    ).fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        store.conn.execute("UPDATE events SET type = 'b' WHERE rowid = ?", (row["rowid"],))
    store.conn.rollback()
    with pytest.raises(sqlite3.IntegrityError):
        store.conn.execute("DELETE FROM events WHERE rowid = ?", (row["rowid"],))
    store.conn.rollback()


def test_durable_checkpoint_persisted_and_verified(store: Store) -> None:
    engine = DurableTaskEngine(store, worker_id="w1")
    engine.register(store.add_project("cp", "/tmp/cp-ws")["project_id"], "t", task_id="task_cp")
    engine.transition("task_cp", DurableState.QUEUED)
    engine.acquire("task_cp")
    engine.transition("task_cp", DurableState.RUNNING)
    cp = engine.write_checkpoint("task_cp", payload={"stage": "halfway"})
    # The checkpoint row really exists in the database.
    stored = store.conn.execute(
        "SELECT * FROM task_checkpoints WHERE checkpoint_id = ?", (cp.checkpoint_id,)
    ).fetchone()
    assert stored is not None
    assert stored["durable_state"] == DurableState.CHECKPOINTED.value
    assert engine.verify_checkpoint(cp) is True
    assert engine.latest_checkpoint("task_cp").checkpoint_id == cp.checkpoint_id


def test_durable_event_chain_integrity_is_real(store: Store) -> None:
    engine = DurableTaskEngine(store, worker_id="w1")
    engine.register(store.add_project("ev", "/tmp/ev-ws")["project_id"], "t", task_id="task_ev")
    engine.transition("task_ev", DurableState.QUEUED)
    engine.transition("task_ev", DurableState.RUNNING)
    engine.acquire("task_ev")
    engine.write_checkpoint("task_ev", payload={"x": 1})
    report = engine.verify_event_integrity("task_ev")
    assert report["ok"] is True
    assert report["count"] >= 1
    # The hash chain is real: the head row matches the last event.
    head = store.conn.execute(
        "SELECT content_hash FROM event_heads WHERE task_id = ?", ("task_ev",)
    ).fetchone()
    last = store.conn.execute(
        "SELECT content_hash FROM events WHERE task_id = ? ORDER BY seq DESC LIMIT 1",
        ("task_ev",),
    ).fetchone()
    assert head["content_hash"] == last["content_hash"]


def test_durable_recovery_replays_from_verified_checkpoint(store: Store) -> None:
    engine = DurableTaskEngine(store, worker_id="crashy")
    engine.register(store.add_project("rec", "/tmp/rec-ws")["project_id"], "t", task_id="task_rec")
    engine.transition("task_rec", DurableState.QUEUED)
    engine.acquire("task_rec")
    engine.transition("task_rec", DurableState.RUNNING)
    engine.write_checkpoint("task_rec", payload={"stage": "before-crash"})
    # Simulate a crash: interrupt the task without a terminal state.
    engine.transition("task_rec", DurableState.INTERRUPTED)
    # A fresh engine recovers from the verified checkpoint.
    resumer = DurableTaskEngine(store, worker_id="resumer")
    plan = resumer.resume_plan("task_rec")
    assert plan.checkpoint is not None
    assert plan.checkpoint.checkpoint_id
    assert plan.state == DurableState.INTERRUPTED
    # Resume re-establishes the lease from the real checkpoint.
    plan2 = resumer.resume("task_rec")
    assert plan2.state == DurableState.QUEUED
    assert resumer.lease_owner("task_rec") == "resumer"


def test_durable_idempotent_registration_creates_one_task(store: Store) -> None:
    engine = DurableTaskEngine(store, worker_id="w1")
    pid = store.add_project("idem", "/tmp/idem-ws")["project_id"]
    first = engine.register(pid, "t", idempotency_key="k1", request={"q": "x"})
    second = engine.register(pid, "t", idempotency_key="k1", request={"q": "x"})
    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert first["task"]["task_id"] == second["task"]["task_id"]
    count = store.conn.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE idempotency_key = 'k1'"
    ).fetchone()["c"]
    assert count == 1

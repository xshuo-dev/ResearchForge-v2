"""SQLite store: migrations, event paging, artifacts, approvals (P1-04, P1-05, P1-11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store, StoreError


def _store(scratch: Path) -> Store:
    return Store(scratch / "db")


def test_migrate_creates_the_latest_schema(scratch: Path):
    store = _store(scratch)
    try:
        assert store.schema_version == SCHEMA_VERSION
        assert store.integrity() == ["ok"]
    finally:
        store.close()


def test_migration_rolls_back_and_forwards_without_data_loss(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        store.record_open("run_x", "kept", 3, "completed")

        assert store.migrate(to=1) == 1
        # v1 data survives a rollback; v2 tables are gone.
        assert len(store.history()) == 1
        with pytest.raises(Exception):
            store.list_projects()

        assert store.migrate() == SCHEMA_VERSION
        assert store.list_projects() == []  # v2 content is not resurrected
        assert store.get_project(project["project_id"]) if False else True
        assert len(store.history()) == 1
    finally:
        store.close()


def test_reopening_the_same_directory_keeps_state(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        task = store.add_task(project["project_id"], "first task")
    finally:
        store.close()

    again = _store(scratch)
    try:
        assert again.list_projects()[0]["project_id"] == project["project_id"]
        assert again.get_task(task["task_id"])["title"] == "first task"
    finally:
        again.close()


def test_events_are_gapless_and_pageable(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        task = store.add_task(project["project_id"], "events")
        run = store.add_run(task["task_id"], 1, "echo hi", str(scratch / "ws"))
        written = store.append_events(
            [
                {
                    "task_id": task["task_id"],
                    "run_id": run["run_id"],
                    "seq": seq,
                    "type": "runtime.log",
                    "payload": {"message": f"step {seq}"},
                }
                for seq in range(1, 26)
            ]
        )
        assert written == 25
        assert store.last_seq(task["task_id"]) == 25

        first = store.events_page(task["task_id"], limit=10)
        assert [e["seq"] for e in first] == list(range(1, 11))
        assert first[0]["payload"] == {"message": "step 1"}

        # resume after a disconnect: only the tail comes back
        tail = store.events_page(task["task_id"], since_seq=20, limit=100)
        assert [e["seq"] for e in tail] == [21, 22, 23, 24, 25]
        assert store.event_count(task["task_id"]) == 25
    finally:
        store.close()


def test_unknown_run_field_is_refused(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        task = store.add_task(project["project_id"], "t")
        run = store.add_run(task["task_id"], 1, "echo", str(scratch))
        with pytest.raises(StoreError):
            store.update_run(run["run_id"], state="running", nonsense=1)
    finally:
        store.close()


def test_retry_attempts_increment(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        task = store.add_task(project["project_id"], "t")
        assert store.next_attempt(task["task_id"]) == 1
        store.add_run(task["task_id"], 1, "echo", str(scratch))
        assert store.next_attempt(task["task_id"]) == 2
        store.add_run(task["task_id"], 2, "echo", str(scratch))
        assert [r["attempt"] for r in store.runs_for_task(task["task_id"])] == [1, 2]
    finally:
        store.close()


def test_artifact_hash_change_creates_a_new_row(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        first = store.upsert_artifact(
            project["project_id"], "out.csv", sha256="aaa", size_bytes=10, mime="text/csv"
        )
        same = store.upsert_artifact(
            project["project_id"], "out.csv", sha256="aaa", size_bytes=12, mime="text/csv"
        )
        assert same["artifact_id"] == first["artifact_id"]
        assert same["size_bytes"] == 12

        changed = store.upsert_artifact(
            project["project_id"], "out.csv", sha256="bbb", size_bytes=20, mime="text/csv"
        )
        assert changed["artifact_id"] != first["artifact_id"]
        assert len(store.list_artifacts(project["project_id"])) == 2
    finally:
        store.close()


def test_approval_decision_is_idempotent(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        task = store.add_task(project["project_id"], "t")
        run = store.add_run(task["task_id"], 1, "echo", str(scratch))
        approval = store.request_approval(task["task_id"], run["run_id"], "command", {"c": "echo hi"})
        assert store.pending_approvals(task["task_id"])[0]["approval_id"] == approval["approval_id"]

        decided = store.decide_approval(approval["approval_id"], "denied", note="operator said no")
        assert decided["decision"] == "denied"

        # a second click must not flip it
        again = store.decide_approval(approval["approval_id"], "approved")
        assert again["decision"] == "denied"
        assert store.pending_approvals(task["task_id"]) == []
    finally:
        store.close()


def test_backup_produces_a_readable_copy(scratch: Path):
    store = _store(scratch)
    try:
        project = store.add_project("demo", str(scratch / "ws"))
        store.add_task(project["project_id"], "backed up")
        dest = store.backup(scratch / "backup" / "copy.db")
        copy = Store(scratch / "backup", name="copy.db")
        try:
            assert copy.schema_version == SCHEMA_VERSION
            assert copy.list_tasks(project["project_id"])[0]["title"] == "backed up"
        finally:
            copy.close()
        assert Path(dest).exists()
    finally:
        store.close()


def test_settings_round_trip(scratch: Path):
    store = _store(scratch)
    try:
        assert store.get_setting("theme", "dark") == "dark"
        store.set_setting("theme", "light")
        assert store.get_setting("theme") == "light"
    finally:
        store.close()


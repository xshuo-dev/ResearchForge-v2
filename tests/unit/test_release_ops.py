"""RC10 unit tests: release operations (manifest, health, metrics, preflight, backup/restore).

Every test drives the real ``ReleaseService`` over a real SQLite ``Store`` - backups are real file
copies with a sha256, restores are real atomic swaps, and every reported number comes from the
database. No static JSON stands in for a real operation.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from runtime.ops.release import APP_FEATURE_CHECKPOINTS, ReleaseError, ReleaseService
from runtime.sidecar.store import SCHEMA_VERSION, Store


def _readonly(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def release(store: Store, scratch: Path) -> ReleaseService:
    return ReleaseService(store, version="0.2.0", backup_dir=scratch / "backups")


def _seed(store: Store) -> str:
    project = store.add_project("Catalyst", str(store.dir) + "/root")
    store.conn.execute(
        "INSERT INTO tasks (task_id, project_id, title, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("t1", project["project_id"], "work", "ok", "now", "now"),
    )
    store.conn.commit()
    return project["project_id"]


# --------------------------------------------------------------------- manifest

def test_manifest_reports_real_schema_and_features(release: ReleaseService, store: Store):
    manifest = release.manifest()
    assert manifest["version"] == "0.2.0"
    assert manifest["schema_version"] == store.schema_version == SCHEMA_VERSION
    assert manifest["tables"] == len(store.table_names())
    assert "backup_runs" in store.table_names()
    assert set(manifest["features"]) == set(APP_FEATURE_CHECKPOINTS)
    assert manifest["features"]["evidence_graph"]["implemented"] == "RC6.1"
    assert manifest["features"]["project_management"]["implemented"] == "RC9"


# ------------------------------------------------------------------------ health

def test_health_is_ok_with_real_integrity(release: ReleaseService):
    health = release.health()
    assert health["ok"] is True
    assert health["integrity"] == ["ok"]
    assert health["schema_version"] == SCHEMA_VERSION
    assert health["last_backup"] is None


def test_health_reports_last_backup_after_backup(release: ReleaseService):
    run = release.backup()
    health = release.health()
    assert health["ok"] is True
    assert health["last_backup"] is not None
    assert health["last_backup"]["run_id"] == run["run_id"]


# ------------------------------------------------------------------------ metrics

def test_metrics_reflect_real_row_and_call_counts(release: ReleaseService, store: Store):
    _seed(store)
    metrics = release.metrics()
    assert metrics["projects"] == 1
    assert metrics["tables"] == len(store.table_names())
    assert metrics["rows"] >= 2
    assert metrics["llm_calls"]["total"] == 0
    assert metrics["llm_calls"]["errors"] == 0


def test_llm_call_stats_aggregate_real_rows(release: ReleaseService, store: Store):
    store.record_llm_call({"request_id": "r1", "trace_id": "tr1", "provider": "deepseek",
                           "model": "x", "input_tokens": 10, "output_tokens": 5,
                           "status": "ok", "retry_count": 0})
    store.record_llm_call({"request_id": "r2", "trace_id": "tr2", "provider": "deepseek",
                           "model": "x", "input_tokens": 20, "output_tokens": 5,
                           "status": "error", "retry_count": 2, "reason": "timeout"})
    llm = release.metrics()["llm_calls"]
    assert llm["total"] == 2
    assert llm["ok"] == 1
    assert llm["errors"] == 1
    assert llm["input_tokens"] == 30
    assert llm["output_tokens"] == 10
    assert llm["retries"] == 2


# ---------------------------------------------------------------------- preflight

def test_preflight_passes_and_lists_checks(release: ReleaseService):
    preflight = release.preflight()
    ids = {c["id"]: c for c in preflight["checks"]}
    assert set(ids) == {"integrity", "schema_tables", "schema_version", "backup"}
    assert ids["integrity"]["status"] == "pass"
    assert ids["schema_tables"]["status"] == "pass"
    assert ids["schema_version"]["status"] == "pass"
    # No backup yet -> warn (not fail): a fresh install is not a broken release.
    assert ids["backup"]["status"] == "warn"
    assert preflight["ok"] is True
    assert preflight["blocked"] is False


def test_preflight_backup_check_passes_after_backup(release: ReleaseService):
    release.backup()
    preflight = release.preflight()
    backup_check = {c["id"]: c for c in preflight["checks"]}["backup"]
    assert backup_check["status"] == "pass"


# ------------------------------------------------------------------------- backup

def test_backup_writes_a_real_verified_file_and_record(release: ReleaseService, store: Store):
    _seed(store)
    run = release.backup()
    assert run["status"] == "ok"
    assert run["integrity"] == "ok"
    assert len(run["sha256"]) == 64
    file_path = Path(run["file_path"])
    assert file_path.is_file()
    assert file_path.stat().st_size == run["byte_size"]
    assert run["table_count"] == len(store.table_names())
    # The recorded counts describe the backup artifact, not the live store (which has since grown
    # by the backup-run record and its audit row). Recompute the artifact's row count to confirm.
    probe = _readonly(file_path)
    try:
        artifact_rows = sum(
            probe.execute(f'SELECT COUNT(*) AS c FROM "{name}"').fetchone()[0]
            for name in (
                r[0]
                for r in probe.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                    " AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            )
        )
    finally:
        probe.close()
    assert run["row_count"] == artifact_rows
    # The recorded run is retrievable.
    assert store.get_backup_run(run["run_id"])["sha256"] == run["sha256"]


def test_backup_runs_are_append_only_history(release: ReleaseService):
    release.backup()
    release.backup()
    runs = release.backup_runs()
    assert len(runs) == 2
    assert len({r["run_id"] for r in runs}) == 2
    assert all(r["status"] == "ok" for r in runs)


# ---------------------------------------------------------------------- restore

def test_restore_reverts_live_db_to_backup_state(release: ReleaseService, store: Store):
    pid = _seed(store)
    run = release.backup()
    # Mutate the live database after the backup.
    store.conn.execute(
        "INSERT INTO tasks (task_id, project_id, title, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("after", pid, "later", "ok", "now", "now"),
    )
    store.conn.commit()
    assert store.conn.execute("SELECT COUNT(*) AS c FROM tasks").fetchone()["c"] == 2

    result = release.restore(run["run_id"])
    assert result["run_id"] == run["run_id"]
    assert result["schema_version"] == SCHEMA_VERSION
    # The post-backup mutation is gone; the store is usable again.
    assert store.conn.execute("SELECT COUNT(*) AS c FROM tasks").fetchone()["c"] == 1
    assert store.conn.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_id = ?", ("after",)
    ).fetchone()["c"] == 0
    assert store.get_project(pid)["project_id"] == pid


def test_restore_keeps_previous_database_aside(release: ReleaseService, store: Store):
    _seed(store)
    run = release.backup()
    result = release.restore(run["run_id"])
    assert result["previous_database"] != ""
    assert Path(result["previous_database"]).is_file()


def test_restore_refuses_unknown_run(release: ReleaseService):
    with pytest.raises(ReleaseError):
        release.restore("bk_does_not_exist")


def test_restore_refuses_missing_backup_file(release: ReleaseService, store: Store):
    _seed(store)
    run = release.backup()
    # Simulate a lost artifact: delete the file behind the recorded run.
    Path(run["file_path"]).unlink()
    with pytest.raises(ReleaseError):
        release.restore(run["run_id"])


def test_restore_refuses_corrupt_backup_file(release: ReleaseService, store: Store, scratch: Path):
    _seed(store)
    run = release.backup()
    # Corrupt the artifact so it is no longer a valid SQLite database.
    Path(run["file_path"]).write_bytes(b"not a sqlite database at all")
    with pytest.raises(ReleaseError):
        release.restore(run["run_id"])

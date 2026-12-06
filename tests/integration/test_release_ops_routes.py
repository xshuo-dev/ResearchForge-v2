"""RC10 route integration: release-operations HTTP routes over a real store.

Drives the real ``Sidecar.handle`` dispatch so the ``/v1/release*`` wiring and the
``ReleaseService``/``Store`` behind it are exercised end-to-end, including a real backup and
a real restore against the live database.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import SCHEMA_VERSION, Store


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def sidecar(store: Store, scratch: Path) -> Sidecar:
    projects_root = scratch / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    return Sidecar(scratch, store, "release-route-token", projects_root)


def _call(sidecar: Sidecar, path: str, method: str = "GET", payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return sidecar.handle(method, f"/v1{path}", body)


def test_manifest_route_reports_live_schema(sidecar: Sidecar):
    status, payload = _call(sidecar, "/release/manifest")
    assert status == 200
    manifest = payload["manifest"]
    assert manifest["version"]
    assert manifest["schema_version"] == SCHEMA_VERSION
    assert manifest["database"].endswith(".db")
    assert "project_management" in manifest["features"]


def test_health_route_is_ok(sidecar: Sidecar):
    status, payload = _call(sidecar, "/release/health")
    assert status == 200
    assert payload["health"]["ok"] is True
    assert payload["health"]["integrity"] == ["ok"]


def test_metrics_route_reports_real_counts(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Ops"})
    pid = created["project"]["project_id"]
    status, payload = _call(sidecar, "/release/metrics")
    assert status == 200
    metrics = payload["metrics"]
    assert metrics["projects"] == 1
    assert metrics["schema_version"] == SCHEMA_VERSION


def test_preflight_route_passes_fresh_install(sidecar: Sidecar):
    status, payload = _call(sidecar, "/release/preflight")
    assert status == 200
    preflight = payload["preflight"]
    assert preflight["ok"] is True
    assert {c["id"] for c in preflight["checks"]} == {
        "integrity", "schema_tables", "schema_version", "backup"
    }


def test_backup_then_restore_route_end_to_end(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Persist"})
    pid = created["project"]["project_id"]

    # Take a real backup.
    status, payload = _call(sidecar, "/release/backup", "POST", {})
    assert status == 200
    run = payload["backup"]
    assert run["status"] == "ok"
    run_id = run["run_id"]

    # Mutate the live database after the backup.
    sidecar.store.conn.execute(
        "INSERT INTO tasks (task_id, project_id, title, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        ("later", pid, "later", "ok", "now", "now"),
    )
    sidecar.store.conn.commit()
    assert sidecar.store.conn.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_id = ?", ("later",)
    ).fetchone()["c"] == 1

    # Restore reverts the live database to the backup state.
    status, payload = _call(sidecar, f"/release/{run_id}/restore", "POST", {})
    assert status == 200
    restore = payload["restore"]
    assert restore["run_id"] == run_id
    assert sidecar.store.conn.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_id = ?", ("later",)
    ).fetchone()["c"] == 0
    # And the store is still usable.
    assert sidecar.store.get_project(pid)["project_id"] == pid


def test_backups_route_lists_recorded_runs(sidecar: Sidecar):
    _call(sidecar, "/release/backup", "POST", {})
    _call(sidecar, "/release/backup", "POST", {})
    status, payload = _call(sidecar, "/release/backups")
    assert status == 200
    assert len(payload["backups"]) == 2
    assert all(r["status"] == "ok" for r in payload["backups"])


def test_restore_route_refuses_unknown_run(sidecar: Sidecar):
    status, payload = _call(sidecar, "/release/bk_nope/restore", "POST", {})
    assert status == 400
    assert "error" in payload


def test_manifest_route_rejects_unknown_subpath(sidecar: Sidecar):
    status, _ = _call(sidecar, "/release/does-not-exist")
    assert status == 404

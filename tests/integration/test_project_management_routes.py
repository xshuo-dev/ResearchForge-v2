"""RC9 route integration: research-project management HTTP routes over a real store.

Drives the real ``Sidecar.handle`` dispatch (the same code path the HTTP handler uses) so the
route wiring and the service/store behind it are exercised end-to-end, without a live socket.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.server import Sidecar
from runtime.sidecar.store import Store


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
    return Sidecar(scratch, store, "route-test-token", projects_root)


def _call(sidecar: Sidecar, path: str, method: str = "GET", payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return sidecar.handle(method, f"/v1{path}", body)


def test_create_project_route_persists_metadata(sidecar: Sidecar):
    status, payload = _call(
        sidecar, "/projects", "POST",
        {"name": "Catalyst", "topic": "catalysis", "discipline": "chemistry"},
    )
    assert status == 200
    project = payload["project"]
    assert project["name"] == "Catalyst"
    assert project["topic"] == "catalysis"
    assert project["status"] == "active"

    status, listed = _call(sidecar, "/projects")
    assert status == 200
    assert any(p["project_id"] == project["project_id"] for p in listed["projects"])


def test_create_project_route_rejects_blank_name(sidecar: Sidecar):
    status, payload = _call(sidecar, "/projects", "POST", {"name": "  "})
    assert status == 400
    assert "name" in payload["error"]


def test_status_and_update_routes(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Lifecycle"})
    pid = created["project"]["project_id"]

    status, payload = _call(sidecar, f"/projects/{pid}/status", "POST", {"status": "paused"})
    assert status == 200
    assert payload["project"]["status"] == "paused"

    # Illegal transition: paused -> completed is legal; completed -> active is not.
    _call(sidecar, f"/projects/{pid}/status", "POST", {"status": "completed"})
    status, payload = _call(sidecar, f"/projects/{pid}/status", "POST", {"status": "active"})
    assert status == 400

    status, payload = _call(sidecar, f"/projects/{pid}", "PATCH", {"name": "Renamed", "topic": "T"})
    assert status == 200
    assert payload["project"]["name"] == "Renamed"
    assert payload["project"]["topic"] == "T"


def test_status_route_rejects_unknown_status(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Bad status"})
    pid = created["project"]["project_id"]
    status, payload = _call(sidecar, f"/projects/{pid}/status", "POST", {"status": "nope"})
    assert status == 400


def test_status_route_404_for_unknown_project(sidecar: Sidecar):
    status, payload = _call(sidecar, "/projects/prj_missing/status", "POST", {"status": "paused"})
    assert status == 404


def test_plan_phases_milestones_routes(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Plan route"})
    pid = created["project"]["project_id"]

    # Phases and milestones are created through the service (routes expose the read views).
    phase = sidecar.projects_service.add_phase(pid, "Literature", order_index=0)
    sidecar.projects_service.add_milestone(
        pid, "Reviewed", phase_id=phase["phase_id"], workflow_stage="literature"
    )

    status, payload = _call(sidecar, f"/projects/{pid}/plan")
    assert status == 200
    plan = payload["plan"]
    assert plan["projectId"] == pid
    assert plan["phases"][0]["title"] == "Literature"
    assert plan["phases"][0]["milestones"][0]["workflow_stage"] == "literature"

    status, payload = _call(sidecar, f"/projects/{pid}/phases")
    assert status == 200
    assert payload["phases"][0]["phase_id"] == phase["phase_id"]

    status, payload = _call(sidecar, f"/projects/{pid}/milestones")
    assert status == 200
    assert payload["milestones"][0]["status"] == "pending"


def test_plan_route_404_for_unknown_project(sidecar: Sidecar):
    status, _ = _call(sidecar, "/projects/prj_missing/plan")
    assert status == 404


def test_archived_project_route_refuses_update(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Archive route"})
    pid = created["project"]["project_id"]
    _call(sidecar, f"/projects/{pid}/status", "POST", {"status": "archived"})
    status, payload = _call(sidecar, f"/projects/{pid}", "PATCH", {"name": "Nope"})
    assert status == 400
    assert "archived" in payload["error"]


# ---------------------------------------------------------------- RC9.3 + RC9.4 routes
def test_archive_route_sets_archived_status(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Archive route2"})
    pid = created["project"]["project_id"]
    status, payload = _call(sidecar, f"/projects/{pid}/archive", "POST", {})
    assert status == 200
    assert payload["project"]["status"] == "archived"
    assert payload["project"]["archived"] == 1


def test_archive_route_404_for_unknown_project(sidecar: Sidecar):
    status, _ = _call(sidecar, "/projects/prj_missing/archive", "POST", {})
    assert status == 404


def test_collection_routes(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Collect route"})
    pid = created["project"]["project_id"]

    status, payload = _call(
        sidecar, f"/projects/{pid}/collect", "POST",
        {"title": "A Paper", "doi": "10.1/X", "authors": ["A"], "tags": ["key"]},
    )
    assert status == 200
    item = payload["item"]
    assert item["doi_normalized"] == "10.1/x"
    assert item["tags"] == ["key"]

    # Dedup: re-collecting the same DOI returns the same item.
    _, again = _call(sidecar, f"/projects/{pid}/collect", "POST", {"title": "Other", "doi": "10.1/x"})
    assert again["item"]["item_id"] == item["item_id"]

    status, payload = _call(sidecar, f"/projects/{pid}/knowledge-base")
    assert status == 200
    assert payload["knowledgeBase"]["itemCount"] == 1

    status, payload = _call(
        sidecar, f"/projects/{pid}/collect/{item['item_id']}/tags", "PUT", {"tags": ["new"]}
    )
    assert status == 200
    assert payload["item"]["tags"] == ["new"]

    status, _ = _call(sidecar, f"/projects/{pid}/collect/{item['item_id']}", "DELETE")
    assert status == 200
    _, kb = _call(sidecar, f"/projects/{pid}/knowledge-base")
    assert kb["knowledgeBase"]["itemCount"] == 0


def test_collect_route_rejects_blank(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Blank collect"})
    pid = created["project"]["project_id"]
    status, payload = _call(sidecar, f"/projects/{pid}/collect", "POST", {"title": "  ", "doi": ""})
    assert status == 400


def test_progress_and_log_routes(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Progress route"})
    pid = created["project"]["project_id"]

    status, payload = _call(sidecar, f"/projects/{pid}/log", "POST", {"event": "plan", "message": "ok"})
    assert status == 200
    assert payload["entry"]["event"] == "plan"

    status, payload = _call(sidecar, f"/projects/{pid}/logs")
    assert status == 200
    assert len(payload["logs"]) == 1

    status, payload = _call(sidecar, f"/projects/{pid}/progress")
    assert status == 200
    progress = payload["progress"]
    assert progress["projectId"] == pid
    assert progress["logs"] == 1
    assert progress["milestones"] == {"total": 0, "achieved": 0}


def test_progress_route_404_for_unknown_project(sidecar: Sidecar):
    status, _ = _call(sidecar, "/projects/prj_missing/progress")
    assert status == 404


def test_log_route_rejected_for_archived_project(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Archived log"})
    pid = created["project"]["project_id"]
    _call(sidecar, f"/projects/{pid}/archive", "POST", {})
    status, payload = _call(sidecar, f"/projects/{pid}/log", "POST", {"event": "x"})
    assert status == 400


# ---------------------------------------------------------------- RC9.5 routes
def test_export_and_import_routes(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Export route"})
    pid = created["project"]["project_id"]
    sidecar.projects_service.add_phase(pid, "Lit", order_index=0)
    sidecar.projects_service.add_log_entry(pid, "plan", message="planned")

    status, payload = _call(sidecar, f"/projects/{pid}/export")
    assert status == 200
    exported = payload["project"]
    assert exported["format"] == "rf.project.v1"
    assert exported["content_sha256"]

    status, payload = _call(sidecar, "/projects/import", "POST", {**exported, "root": "imported-root"})
    assert status == 200
    assert payload["project"]["project_id"] != pid

    # Tampered import is refused.
    bad = dict(exported)
    bad["phases"] = [{"phase_id": "x", "title": "tampered"}]
    status, payload = _call(sidecar, "/projects/import", "POST", {**bad, "root": "bad-root"})
    assert status == 400


def test_snapshot_routes(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Snapshot route"})
    pid = created["project"]["project_id"]
    sidecar.projects_service.add_phase(pid, "Lit")

    status, payload = _call(sidecar, f"/projects/{pid}/snapshot", "POST", {"label": "checkpoint"})
    assert status == 200
    snapshot_id = payload["snapshot"]["snapshot_id"]
    assert payload["snapshot"]["snapshot_for"] == "checkpoint"

    status, payload = _call(sidecar, f"/projects/{pid}/snapshots")
    assert status == 200
    assert payload["snapshots"][0]["snapshot_id"] == snapshot_id

    # Mutate, then restore.
    sidecar.projects_service.add_phase(pid, "Extra")
    assert len(sidecar.projects_service.list_phases(pid)) == 2
    status, payload = _call(
        sidecar, f"/projects/{pid}/snapshot/{snapshot_id}/restore", "POST", {}
    )
    assert status == 200
    assert len(sidecar.projects_service.list_phases(pid)) == 1


def test_versions_route_reads_rc8_revisions(sidecar: Sidecar):
    _, created = _call(sidecar, "/projects", "POST", {"name": "Versions route"})
    pid = created["project"]["project_id"]
    status, _ = _call(sidecar, f"/projects/{pid}/versions")
    assert status == 200
    # No RC8 revisions -> empty but real.
    _, payload = _call(sidecar, f"/projects/{pid}/versions")
    assert payload["versions"] == []


def test_versions_route_404_for_unknown_project(sidecar: Sidecar):
    status, _ = _call(sidecar, "/projects/prj_missing/versions")
    assert status == 404

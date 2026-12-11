"""RC12 integration tests: RC12 project routes driven through the real Sidecar dispatch.

Every route is exercised against a real store and real service; nothing is mocked.
"""

from __future__ import annotations

import json
import time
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
    sidecar = Sidecar(scratch, store, "rc12-token", projects_root)
    try:
        yield sidecar
    finally:
        # The DAG scheduler runs background threads that keep writing to the store.
        # Cancel and drain every non-terminal run so the threads stop before the
        # store connection closes and the scratch directory is deleted.
        for run in sidecar.dag.list_runs():
            if run.get("state") in ("running", "created", "cancelling", "paused"):
                try:
                    sidecar.dag.cancel(run["dag_id"])
                except Exception:  # noqa: BLE001 - best-effort step: the failure is surfaced by the caller
                    pass
        deadline = time.time() + 10.0
        while time.time() < deadline:
            pending = [
                r["dag_id"]
                for r in sidecar.dag.list_runs()
                if r.get("state") in ("running", "created", "cancelling", "paused")
            ]
            if not pending:
                break
            time.sleep(0.05)


def _call(sidecar: Sidecar, path: str, method: str = "GET", payload=None):
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    return sidecar.handle(method, f"/v1{path}", body)


def _mk(sidecar: Sidecar, **kw):
    payload = {"name": "Proj"}
    payload.update(kw)
    status, body = _call(sidecar, "/projects", "POST", payload)
    assert status == 200, body
    return body["project"]


def test_search_project_route(sidecar: Sidecar):
    _mk(sidecar, name="Catalysis", topic="chemistry", tags=["catalyst"])
    _mk(sidecar, name="Vision", topic="computer vision", tags=["cv"])
    status, body = _call(sidecar, "/projects?q=catalys")
    assert status == 200
    assert len(body["projects"]) == 1
    assert body["projects"][0]["name"] == "Catalysis"


def test_include_archived_search(sidecar: Sidecar):
    project = _mk(sidecar, name="Old")
    _call(sidecar, f"/projects/{project['project_id']}/archive", "POST")
    status, body = _call(sidecar, "/projects?q=Old")
    assert status == 200
    assert body["projects"] == []
    status, body = _call(sidecar, "/projects?q=Old&includeArchived=1")
    assert status == 200
    assert len(body["projects"]) == 1


def test_clone_project_route(sidecar: Sidecar):
    src = _mk(sidecar, name="Source", topic="t", research_questions=["q"], tags=["a"], goals=["g"])
    _call(sidecar, f"/projects/{src['project_id']}/phases", "GET")  # ensure project exists
    status, body = _call(sidecar, "/projects/clone", "POST", {"projectId": src["project_id"], "name": "Copy"})
    assert status == 200
    clone = body["project"]
    assert clone["project_id"] != src["project_id"]
    assert clone["name"] == "Copy"
    assert clone["topic"] == "t"
    assert clone["research_questions"] == ["q"]
    assert clone["tags"] == ["a"]
    assert clone["goals"] == ["g"]


def test_clone_missing_project_returns_404(sidecar: Sidecar):
    status, body = _call(sidecar, "/projects/clone", "POST", {"projectId": "prj_missing"})
    assert status == 404


def test_clone_requires_project_id(sidecar: Sidecar):
    status, body = _call(sidecar, "/projects/clone", "POST", {"name": "x"})
    assert status == 400


def test_project_context_route(sidecar: Sidecar):
    project = _mk(sidecar, name="Ctx", goals=["G1"], research_questions=["Q1"])
    _call(sidecar, f"/projects/{project['project_id']}/memory", "POST",
          {"kind": "hypothesis", "body": "H1"})
    status, body = _call(sidecar, f"/projects/{project['project_id']}/context")
    assert status == 200
    context = body["context"]
    assert context["goals"] == ["G1"]
    assert context["researchQuestions"] == ["Q1"]
    assert "hypothesis" in context["memory"]


def test_memory_add_list_update_routes(sidecar: Sidecar):
    project = _mk(sidecar, name="Mem")
    status, body = _call(sidecar, f"/projects/{project['project_id']}/memory", "POST",
                         {"kind": "goal", "body": "Goal A", "title": "GA"})
    assert status == 200
    memory = body["memory"]
    mid = memory["memory_id"]
    status, body = _call(sidecar, f"/projects/{project['project_id']}/memory")
    assert status == 200
    assert len(body["memories"]) == 1
    status, body = _call(sidecar, f"/projects/{project['project_id']}/memory/{mid}", "PUT",
                         {"body": "Goal A updated"})
    assert status == 200
    assert body["memory"]["body"] == "Goal A updated"


def test_memory_rejects_bad_kind(sidecar: Sidecar):
    project = _mk(sidecar, name="Mem")
    status, body = _call(sidecar, f"/projects/{project['project_id']}/memory", "POST",
                         {"kind": "nope", "body": "x"})
    assert status == 400


def test_memory_unknown_project_returns_404(sidecar: Sidecar):
    status, body = _call(sidecar, "/projects/prj_missing/memory", "POST", {"kind": "goal", "body": "x"})
    assert status == 404


def test_risks_routes(sidecar: Sidecar):
    project = _mk(sidecar, name="Risk")
    status, body = _call(sidecar, f"/projects/{project['project_id']}/risks", "POST",
                         {"title": "Data scarcity", "severity": "high"})
    assert status == 200
    risk = body["risk"]
    rid = risk["risk_id"]
    status, body = _call(sidecar, f"/projects/{project['project_id']}/risks")
    assert status == 200
    assert len(body["risks"]) == 1
    status, body = _call(sidecar, f"/projects/{project['project_id']}/risks/{rid}/status", "PUT",
                         {"status": "mitigated"})
    assert status == 200
    assert body["risk"]["status"] == "mitigated"


def test_risks_reject_bad_severity(sidecar: Sidecar):
    project = _mk(sidecar, name="Risk")
    status, body = _call(sidecar, f"/projects/{project['project_id']}/risks", "POST",
                         {"title": "x", "severity": "nope"})
    assert status == 400


def test_budget_route(sidecar: Sidecar):
    project = _mk(sidecar, name="Budget")
    status, body = _call(sidecar, f"/projects/{project['project_id']}/budget")
    assert status == 200
    assert body["budget"]["tasks"] == 0
    assert "costCny" in body["budget"]


def test_dag_pause_resume_routes(sidecar: Sidecar):
    project = _mk(sidecar, name="DAG")
    status, body = _call(sidecar, "/dag/runs", "POST", {
        "projectId": project["project_id"], "goal": "g",
        "nodes": [{"nodeId": "n1", "title": "T1", "agent": "research-planner"}],
    })
    assert status == 200
    dag_id = body["dagId"]
    status, body = _call(sidecar, f"/dag/runs/{dag_id}/pause", "POST")
    assert status == 200
    assert body["paused"] is True
    status, body = _call(sidecar, f"/dag/runs/{dag_id}/resume", "POST")
    assert status == 200
    assert body["resumed"] is True


def test_dag_node_approve_route(sidecar: Sidecar):
    project = _mk(sidecar, name="Approve")
    status, body = _call(sidecar, "/dag/runs", "POST", {
        "projectId": project["project_id"], "goal": "g",
        "nodes": [{"nodeId": "n1", "title": "T1", "agent": "research-planner"}],
    })
    assert status == 200
    dag_id = body["dagId"]
    status, body = _call(sidecar, f"/dag/runs/{dag_id}/nodes/n1/approve", "POST",
                         {"decision": "approved", "decidedBy": "tester"})
    assert status == 200
    assert body["node"]["approval_state"] == "approved"
    status, body = _call(sidecar, f"/dag/runs/{dag_id}/nodes/n1/approve", "POST",
                         {"decision": "bogus"})
    assert status == 400


def test_dag_node_patch_route(sidecar: Sidecar):
    project = _mk(sidecar, name="Patch")
    status, body = _call(sidecar, "/dag/runs", "POST", {
        "projectId": project["project_id"], "goal": "g",
        "nodes": [{"nodeId": "n1", "title": "T1", "agent": "research-planner"}],
    })
    assert status == 200
    dag_id = body["dagId"]
    status, body = _call(sidecar, f"/dag/runs/{dag_id}/nodes/n1", "PATCH",
                         {"title": "T2", "priority": 3, "assignee": "alice",
                          "requiresApproval": True, "outputs": ["a.md"]})
    assert status == 200
    node = body["node"]
    assert node["title"] == "T2"
    assert node["priority"] == 3
    assert node["assignee"] == "alice"
    assert node["requires_approval"] == 1
    assert node["outputs"] == ["a.md"]

"""RC12 end-to-end: research project management over a real sidecar process.

Drives the production HTTP path (a real sidecar subprocess on a real port, a real
SQLite database) for the RC12 surface: project creation with research metadata,
search, clone, project-scoped memory, risks, budget, conversation-plan confirmation
that creates a real project + task DAG + memory, and DAG node control (priority /
assignee / approval gating / pause-resume) without needing a live model.

The DAG is created with an approval-gated node, so nothing dispatches until a real
approval is recorded - this exercises the control surface honestly and offline.
Model-driven plan generation is covered by the orchestrator/real-model e2e tests and
is not required here.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from tests.support.sidecar import Sidecar


@pytest.fixture()
def sidecar(scratch_session):
    with Sidecar(scratch_session / "state", scratch_session / "projects") as service:
        yield service


def _wait_dag_idle(sidecar: Sidecar, dag_id: str, timeout: float = 10.0) -> dict:
    """Wait until the DAG is paused/terminal so the scheduler is not dispatching."""
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        status, run = sidecar.call("GET", f"/v1/dag/runs/{dag_id}")
        if status == 200:
            last = run
            state = (run.get("dag") or {}).get("state")
            if state in ("paused", "completed", "failed", "cancelled", "interrupted", "partial"):
                return run
        time.sleep(0.05)
    return last


def test_create_project_with_research_metadata(sidecar: Sidecar):
    status, body = sidecar.call(
        "POST",
        "/v1/projects",
        {
            "name": "智慧农业病虫害识别",
            "topic": "计算机视觉在智慧农业中的应用",
            "discipline": "计算机科学",
            "researchQuestions": ["如何用 CV 识别病虫害？"],
            "scope": "仅限温室场景",
            "method": "实证研究",
            "tags": ["cv", "agri"],
            "members": ["alice"],
            "goals": ["完成一篇学术论文"],
        },
    )
    assert status == 200, body
    project = body["project"]
    assert project["research_questions"] == ["如何用 CV 识别病虫害？"]
    assert project["scope"] == "仅限温室场景"
    assert project["tags"] == ["cv", "agri"]
    assert project["goals"] == ["完成一篇学术论文"]

    # The data is really persisted and readable through a fresh listing.
    status, listed = sidecar.call("GET", "/v1/projects")
    assert status == 200
    row = next(p for p in listed["projects"] if p["project_id"] == project["project_id"])
    assert row["topic"] == "计算机视觉在智慧农业中的应用"


def test_attach_existing_folder_as_project(sidecar: Sidecar, scratch_session):
    """An operator-picked folder becomes a project without being copied."""
    folder = scratch_session / "my-local-code"
    folder.mkdir(exist_ok=True)
    (folder / "README.md").write_text("# local research code\n", encoding="utf-8")

    status, body = sidecar.call(
        "POST", "/v1/projects", {"attachExisting": True, "root": str(folder)}
    )
    assert status == 200, body
    project = body["project"]
    assert Path(project["root"]).resolve() == folder.resolve()
    # The folder name is the fallback project name: nothing is invented.
    assert project["name"] == "my-local-code"

    # The registered project really reads files from that folder and stays inside it.
    status, listing = sidecar.call("GET", f"/v1/projects/{project['project_id']}/files")
    assert status == 200, listing
    names = {str(item.get("rel") or item.get("name")) for item in listing.get("files", [])}
    assert "README.md" in names


def test_attach_rejects_relative_or_missing_folder(sidecar: Sidecar, scratch_session):
    status, body = sidecar.call(
        "POST", "/v1/projects", {"attachExisting": True, "root": "relative/path"}
    )
    assert status == 400, body

    missing = scratch_session / "does-not-exist"
    status, body = sidecar.call(
        "POST", "/v1/projects", {"attachExisting": True, "root": str(missing)}
    )
    assert status == 400, body


def test_search_and_clone_over_http(sidecar: Sidecar):
    status, created = sidecar.call(
        "POST", "/v1/projects", {"name": "Catalysis study", "topic": "chemistry", "tags": ["catalyst"]}
    )
    assert status == 200
    pid = created["project"]["project_id"]

    status, found = sidecar.call("GET", "/v1/projects?q=catalys")
    assert status == 200
    assert [p["project_id"] for p in found["projects"]] == [pid]

    status, clone = sidecar.call("POST", "/v1/projects/clone", {"projectId": pid, "name": "Clone"})
    assert status == 200
    assert clone["project"]["project_id"] != pid
    assert clone["project"]["topic"] == "chemistry"
    assert clone["project"]["tags"] == ["catalyst"]


def test_project_memory_and_context_scoped(sidecar: Sidecar):
    status, created = sidecar.call("POST", "/v1/projects", {"name": "Memory project", "goals": ["G1"]})
    assert status == 200
    pid = created["project"]["project_id"]

    status, body = sidecar.call("POST", f"/v1/projects/{pid}/memory", {"kind": "hypothesis", "body": "H1"})
    assert status == 200
    assert body["memory"]["kind"] == "hypothesis"

    status, mem = sidecar.call("GET", f"/v1/projects/{pid}/memory")
    assert status == 200
    assert len(mem["memories"]) == 1

    status, ctx = sidecar.call("GET", f"/v1/projects/{pid}/context")
    assert status == 200
    assert ctx["context"]["goals"] == ["G1"]
    assert "hypothesis" in ctx["context"]["memory"]

    # Memory is project-scoped: a second project has none of it.
    status, other = sidecar.call("POST", "/v1/projects", {"name": "Other"})
    other_id = other["project"]["project_id"]
    status, mem2 = sidecar.call("GET", f"/v1/projects/{other_id}/memory")
    assert status == 200
    assert mem2["memories"] == []


def test_risks_and_budget_over_http(sidecar: Sidecar):
    status, created = sidecar.call("POST", "/v1/projects", {"name": "Risk project"})
    assert status == 200
    pid = created["project"]["project_id"]

    status, body = sidecar.call(
        "POST", f"/v1/projects/{pid}/risks", {"title": "数据不足", "severity": "high"}
    )
    assert status == 200
    rid = body["risk"]["risk_id"]

    status, body = sidecar.call("PUT", f"/v1/projects/{pid}/risks/{rid}/status", {"status": "mitigated"})
    assert status == 200
    assert body["risk"]["status"] == "mitigated"

    status, body = sidecar.call("GET", f"/v1/projects/{pid}/budget")
    assert status == 200
    assert body["budget"]["tasks"] == 0
    assert "costCny" in body["budget"]


def test_conversation_confirm_creates_real_project_and_tasks(sidecar: Sidecar):
    status, conv = sidecar.call("POST", "/v1/conversations", {"title": "新对话"})
    assert status == 200
    conv_id = conv["conversation"]["conversation_id"]

    plan = {
        "projectTitle": "对话创建的项目",
        "researchDirection": "人工智能与智慧农业",
        "discipline": "计算机科学",
        "degree": "",
        "goals": ["完成论文"],
        "researchQuestions": ["如何应用 CV？"],
        "scope": "温室场景",
        "method": "实证",
        "tasks": [
            {"id": "t1", "title": "文献综述", "description": "检索文献", "agent": "literature-agent", "dependsOn": []},
            {"id": "t2", "title": "撰写", "description": "写论文", "agent": "writing-agent", "dependsOn": ["t1"]},
        ],
    }
    status, result = sidecar.call("POST", f"/v1/conversations/{conv_id}/confirm", {"plan": plan})
    assert status == 200, result
    project = result["project"]
    assert project["name"] == "对话创建的项目"
    assert project["topic"] == "人工智能与智慧农业"
    assert len(result["tasks"]) == 2

    # The conversation is linked to the real project and memory was recorded.
    status, ctx = sidecar.call("GET", f"/v1/projects/{project['project_id']}/context")
    assert status == 200
    assert ctx["context"]["goals"] == ["完成论文"]
    assert ctx["context"]["researchQuestions"] == ["如何应用 CV？"]
    assert ctx["context"]["memoryCount"] >= 2


def test_dag_node_control_and_pause_resume(sidecar: Sidecar):
    status, created = sidecar.call("POST", "/v1/projects", {"name": "DAG control"})
    assert status == 200
    pid = created["project"]["project_id"]

    # An approval-gated node: it must not dispatch until a real approval is given.
    status, started = sidecar.call(
        "POST",
        "/v1/dag/runs",
        {
            "projectId": pid,
            "goal": "研究目标",
            "nodes": [
                {"nodeId": "n1", "title": "文献", "agent": "literature-agent", "requiresApproval": True},
            ],
        },
    )
    assert status == 200, started
    dag_id = started["dagId"]

    # Pause the run so the scheduler holds; control fields are real and persisted.
    status, paused = sidecar.call("POST", f"/v1/dag/runs/{dag_id}/pause")
    assert status == 200
    assert paused["paused"] is True

    status, run = sidecar.call("GET", f"/v1/dag/runs/{dag_id}")
    assert status == 200
    node = run["nodes"][0]
    assert node["requires_approval"] == 1
    assert node["approval_state"] in ("", "pending")

    # Record a real approval, then resume - the approval state is persisted.
    status, appr = sidecar.call("POST", f"/v1/dag/runs/{dag_id}/nodes/n1/approve", {"decision": "approved"})
    assert status == 200
    assert appr["node"]["approval_state"] == "approved"

    status, resumed = sidecar.call("POST", f"/v1/dag/runs/{dag_id}/resume")
    assert status == 200
    assert resumed["resumed"] is True
    # The node is approval-gated; without a model it may stay waiting/blocked, but it
    # must never be reported as completed unless a real deliverable exists.
    _wait_dag_idle(sidecar, dag_id)
    status, run = sidecar.call("GET", f"/v1/dag/runs/{dag_id}")
    assert status == 200
    state = (run.get("dag") or {}).get("state")
    assert state != "completed"


def test_archive_project_blocks_further_writes(sidecar: Sidecar):
    status, created = sidecar.call("POST", "/v1/projects", {"name": "Archive me"})
    assert status == 200
    pid = created["project"]["project_id"]

    status, body = sidecar.call("POST", f"/v1/projects/{pid}/archive")
    assert status == 200
    assert body["project"]["status"] == "archived"

    status, body = sidecar.call("POST", f"/v1/projects/{pid}/memory", {"kind": "goal", "body": "x"})
    assert status == 400
    assert "archived" in body["error"]

    # The archived project is still readable and listed with the archived filter.
    status, found = sidecar.call("GET", "/v1/projects?q=Archive&includeArchived=1")
    assert status == 200
    assert len(found["projects"]) == 1

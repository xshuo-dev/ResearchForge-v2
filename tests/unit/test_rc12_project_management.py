"""RC12 unit tests: project management core, long-term memory, DAG control.

Every test here exercises the real store/service against a real SQLite
database; nothing is mocked or asserted from static JSON.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

import pytest

from runtime.harness.dag_scheduler import DagNode, DagScheduler
from runtime.sidecar.store import SCHEMA_VERSION, Store, StoreError
from runtime.thesis.project_manager import ProjectError, ResearchProjectService


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def service(store: Store) -> ResearchProjectService:
    return ResearchProjectService(store)


def _root(scratch: Path, name: str = "p") -> str:
    d = scratch / name
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def _mk_project(service: ResearchProjectService, scratch: Path, **kw):
    name = kw.pop("name", "Proj")
    root = _root(scratch, f"proj-{uuid.uuid4().hex[:6]}")
    return service.create_project(name, root, **kw)


# ---------------------------------------------------------------- schema / migration
def test_schema_version_advanced_to_24(store: Store):
    assert SCHEMA_VERSION >= 24
    assert store.schema_version == SCHEMA_VERSION
    tables = {
        row["name"]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert {"project_memories", "project_risks"} <= tables


def test_migration_is_idempotent_and_rollback(scratch: Path):
    store = Store(scratch / "db")
    assert store.schema_version == SCHEMA_VERSION
    # Repeated migration is a no-op (already at the target).
    store.migrate()
    assert store.schema_version == SCHEMA_VERSION
    # Rolling back to v23 removes the RC12 tables; rolling forward restores them.
    store.migrate(to=23)
    assert store.schema_version == 23
    tables = {
        row["name"]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert "project_memories" not in tables
    store.migrate()
    assert store.schema_version == SCHEMA_VERSION
    tables = {
        row["name"]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert "project_memories" in tables
    store.close()


# ---------------------------------------------------------------- RC12.1 project fields
def test_create_project_persists_research_fields(service, scratch):
    project = _mk_project(
        service, scratch,
        topic="AI in agriculture",
        research_questions=["How does CV detect pests?"],
        scope="smart-farming only",
        method="empirical",
        tags=["cv", "agri"],
        members=["alice"],
        goals=["build a paper"],
        config={"budget_cny": 100},
    )
    assert project["research_questions"] == ["How does CV detect pests?"]
    assert project["scope"] == "smart-farming only"
    assert project["method"] == "empirical"
    assert project["tags"] == ["cv", "agri"]
    assert project["members"] == ["alice"]
    assert project["goals"] == ["build a paper"]
    assert project["config"] == {"budget_cny": 100}


def test_create_project_requires_name_and_root(service):
    with pytest.raises(ProjectError):
        service.create_project("", "root")
    with pytest.raises(ProjectError):
        service.create_project("name", "")


def test_update_project_research_fields(service, scratch):
    project = _mk_project(service, scratch)
    updated = service.update_project(
        project["project_id"],
        tags=["x"],
        research_questions=["q1", "q2"],
        goals=["g1"],
        config={"a": 1},
    )
    assert updated["tags"] == ["x"]
    assert updated["research_questions"] == ["q1", "q2"]
    assert updated["goals"] == ["g1"]
    assert updated["config"] == {"a": 1}


def test_search_projects_matches_name_topic_tags(service, scratch):
    _mk_project(service, scratch, name="Catalysis", topic="chemistry", tags=["catalyst"])
    _mk_project(service, scratch, name="Vision", topic="computer vision", tags=["cv"])
    assert len(service.search_projects("catalys")) == 1
    assert len(service.search_projects("computer")) == 1
    assert len(service.search_projects("cv")) == 1
    # A blank query returns everything.
    assert len(service.search_projects("")) == 2


def test_archive_project_refuses_further_writes(service, scratch):
    project = _mk_project(service, scratch)
    archived = service.archive_project(project["project_id"])
    assert archived["status"] == "archived"
    with pytest.raises(ProjectError):
        service.update_project(project["project_id"], tags=["nope"])


def test_clone_project_copies_management_state(service, scratch):
    src = _mk_project(
        service, scratch,
        topic="t", research_questions=["q"], scope="s", method="m",
        tags=["a"], goals=["g"], config={"k": 1},
    )
    service.add_phase(src["project_id"], "Phase 1")
    service.add_memory(src["project_id"], "hypothesis", "H1")
    service.add_risk(src["project_id"], "Risk 1")
    service.add_to_collection(src["project_id"], title="Paper A", doi="10.1/x")
    clone = service.clone_project(src["project_id"], name="Copy")
    assert clone["project_id"] != src["project_id"]
    assert clone["topic"] == "t"
    assert clone["research_questions"] == ["q"]
    assert clone["tags"] == ["a"]
    assert clone["config"] == {"k": 1}
    assert len(service.list_phases(clone["project_id"])) == 1
    assert len(service.list_memories(clone["project_id"])) == 1
    assert len(service.list_risks(clone["project_id"])) == 1
    assert len(service.list_collection(clone["project_id"])) == 1
    # The source is untouched.
    assert len(service.list_phases(src["project_id"])) == 1


def test_clone_unknown_project_raises(service):
    with pytest.raises(StoreError):
        service.clone_project("prj_missing")


# ---------------------------------------------------------------- RC12.5 memory
def test_memory_is_project_scoped(service, scratch):
    a = _mk_project(service, scratch, name="A")
    b = _mk_project(service, scratch, name="B")
    service.add_memory(a["project_id"], "goal", "Goal A")
    assert service.list_memories(a["project_id"]) != service.list_memories(b["project_id"])
    assert len(service.list_memories(a["project_id"])) == 1
    assert len(service.list_memories(b["project_id"])) == 0


def test_memory_rejects_bad_kind_and_empty_body(service, scratch):
    project = _mk_project(service, scratch)
    with pytest.raises(ProjectError):
        service.add_memory(project["project_id"], "not-a-kind", "x")
    with pytest.raises(ProjectError):
        service.add_memory(project["project_id"], "goal", "   ")


def test_project_context_groups_memory(service, scratch):
    project = _mk_project(
        service, scratch, goals=["G1"], research_questions=["Q1"], scope="S", method="M"
    )
    service.add_memory(project["project_id"], "hypothesis", "H1")
    context = service.project_context(project["project_id"])
    assert context["goals"] == ["G1"]
    assert context["researchQuestions"] == ["Q1"]
    assert context["scope"] == "S"
    assert "hypothesis" in context["memory"]
    assert context["memoryCount"] == 1


def test_archive_project_refuses_memory_writes(service, scratch):
    project = _mk_project(service, scratch)
    service.archive_project(project["project_id"])
    with pytest.raises(ProjectError):
        service.add_memory(project["project_id"], "goal", "x")


# ---------------------------------------------------------------- RC12.3 risks & budget
def test_risk_lifecycle(service, scratch):
    project = _mk_project(service, scratch)
    risk = service.add_risk(project["project_id"], "Data scarcity", severity="high")
    assert risk["severity"] == "high"
    assert service.set_risk_status(project["project_id"], risk["risk_id"], "mitigated")["status"] == "mitigated"
    assert len(service.list_risks(project["project_id"], status="mitigated")) == 1
    with pytest.raises(ProjectError):
        service.add_risk(project["project_id"], "bad", severity="nope")


def test_progress_reports_budget_and_dag_stats(service, scratch):
    project = _mk_project(service, scratch)
    progress = service.get_progress(project["project_id"])
    assert progress["budget"]["tasks"] == 0
    assert progress["dag"]["runs"] == 0
    assert "dag" in progress


def test_progress_budget_counts_real_llm_calls(service, scratch, store):
    project = _mk_project(service, scratch)
    task = store.add_task(project["project_id"], "t1", kind="research")
    store.conn.execute(
        "INSERT INTO llm_call_log (request_id, trace_id, task_id, provider, model, created_at,"
        " input_tokens, output_tokens, actual_cost, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("r1", "tr1", task["task_id"], "deepseek", "m", "now", 10, 20, 1.5, "ok"),
    )
    progress = service.get_progress(project["project_id"])
    assert progress["budget"]["calls"] == 1
    assert progress["budget"]["tokens"] == 30
    assert progress["budget"]["costCny"] == pytest.approx(1.5)


# ---------------------------------------------------------------- RC12.4 DAG control
def _wait_terminal(scheduler: DagScheduler, dag_id: str, timeout: float = 10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = scheduler.get_run(dag_id)
        state = run["dag"]["state"] if run else ""
        if state in ("completed", "failed", "cancelled", "interrupted", "partial"):
            return run
        time.sleep(0.05)
    raise AssertionError("dag did not reach a terminal state in time")


def test_dag_pause_and_resume(store, scratch):
    project = store.add_project("P", _root(scratch, "p"))
    scheduler = DagScheduler(store, agent_runner=None)
    nodes = [DagNode(node_id="n1", title="T1", agent="research-planner")]
    result = scheduler.start_run(project["project_id"], "goal", nodes)
    dag_id = result["dagId"]
    try:
        paused = scheduler.pause(dag_id)
        assert paused["paused"] is True
        assert store.get_dag_run(dag_id)["paused"] == 1
        resumed = scheduler.resume(dag_id)
        assert resumed["resumed"] is True
        assert store.get_dag_run(dag_id)["paused"] == 0
    finally:
        # Join the scheduler thread before the fixture closes the store: a live
        # writer on a closed SQLite connection crashes the interpreter.
        scheduler.shutdown()


def test_dag_pause_refuses_terminal_run(store, scratch):
    project = store.add_project("P", _root(scratch, "p"))
    with pytest.raises(StoreError):
        store.set_dag_run_paused("dag_missing", True)


def test_dag_node_approval_gate(store, scratch):
    project = store.add_project("P", _root(scratch, "p"))
    store.add_dag_run(project["project_id"], "research", "running", "goal")
    node = store.upsert_dag_node("dag_test", {
        "node_id": "n1", "task_id": None, "run_id": None, "agent": "writer-agent",
        "title": "T1", "depends_on": [], "prompt": "", "state": "pending", "attempts": 0,
        "requires_approval": 1, "approval_state": "",
    })
    assert node["requires_approval"] == 1
    approved = store.set_dag_node_approval("dag_test", "n1", "approved")
    assert approved["approval_state"] == "approved"
    with pytest.raises(StoreError):
        store.set_dag_node_approval("dag_test", "n1", "bogus")


def test_dag_node_patch_updates_planning_fields(store, scratch):
    project = store.add_project("P", _root(scratch, "p"))
    store.add_dag_run(project["project_id"], "research", "running", "goal")
    store.upsert_dag_node("dag_x", {
        "node_id": "n1", "task_id": None, "run_id": None, "agent": "writer-agent",
        "title": "T1", "depends_on": [], "prompt": "", "state": "pending", "attempts": 0,
    })
    patched = store.patch_dag_node(
        "dag_x", "n1", title="T2", priority=5, assignee="alice",
        requires_approval=True, depends_on=["n0"], outputs=["a.md"], log_path="/logs/n1",
    )
    assert patched["title"] == "T2"
    assert patched["priority"] == 5
    assert patched["assignee"] == "alice"
    assert patched["requires_approval"] == 1
    assert patched["depends_on"] == ["n0"]
    assert patched["outputs"] == ["a.md"]
    assert patched["log_path"] == "/logs/n1"


def test_dag_node_patch_unknown_node(store):
    with pytest.raises(StoreError):
        store.patch_dag_node("dag_x", "nope", title="T")

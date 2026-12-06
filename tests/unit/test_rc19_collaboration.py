"""RC19 multi-agent collaboration: real SQLite, deterministic reviewers, failure recovery."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.collaboration import (
    COMPLETED,
    FAILED,
    PARTIAL,
    ROLE_AGENTS,
    CollaborationError,
    CollaborationService,
)
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.review_engine import (
    DATA_REVIEWER,
    EVIDENCE_REVIEWER,
    LITERATURE_REVIEWER,
    METHODOLOGY_REVIEWER,
    REVIEWER_ROLES,
    ReviewEngine,
)


@pytest.fixture()
def env(scratch: Path):
    store = Store(scratch / "db")
    project = store.add_project("RC19 协作项目", str(scratch / "ws"))
    project_id = project["project_id"]
    graph = EvidenceGraphService(store)
    claim = graph.create_claim(
        project_id, "The catalyst increases the reaction rate by 25 percent."
    )
    source = graph.create_source(project_id, "pdf", title="Paper", doi="10.9/x")
    evidence = graph.create_evidence(
        project_id, "The catalyst increases the reaction rate by 25 percent."
    )
    locator = graph.create_locator(project_id, source["source_id"], "page", page=4)
    graph.link_evidence_source(
        project_id, evidence["evidence_id"], source["source_id"]
    )
    graph.link_evidence_locator(
        project_id, evidence["evidence_id"], locator["locator_id"]
    )
    graph.link_claim_evidence(
        project_id, claim["claim_id"], evidence["evidence_id"], "support"
    )
    service = CollaborationService(store, graph, ReviewEngine(graph, store))
    try:
        yield service, store, graph, project_id
    finally:
        store.close()


def test_schema_v31_is_additive_and_idempotent(env):
    _, store, _, _ = env
    assert SCHEMA_VERSION >= 31
    assert store.schema_version == SCHEMA_VERSION
    assert store.migrate() == SCHEMA_VERSION
    tables = {
        row["name"]
        for row in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    assert {"collab_runs", "collab_tasks"} <= tables


def test_every_role_is_bound_to_a_registered_agent():
    assert set(ROLE_AGENTS) == set(REVIEWER_ROLES)
    assert len(set(ROLE_AGENTS.values())) == len(ROLE_AGENTS)
    from runtime.harness.agent_registry import AgentRegistry

    registry = AgentRegistry()
    for agent_id in ROLE_AGENTS.values():
        assert registry.require(agent_id).id == agent_id


def test_run_review_persists_run_tasks_and_report(env):
    service, store, _, project_id = env
    result = service.run_review(project_id, "paper.md", created_by="tester")

    run = result["run"]
    assert run["state"] == COMPLETED
    assert run["reviewerCount"] == len(REVIEWER_ROLES)
    assert run["taskCount"] == len(REVIEWER_ROLES)
    assert run["failedTasks"] == 0
    assert run["executionMode"] == "deterministic"
    assert run["totalTokens"] == 0
    assert run["estimatedCostUsd"] == 0.0
    assert run["reviewRunId"] == result["review"]["runId"]

    tasks = store.list_collab_tasks(project_id, run["runId"])
    assert len(tasks) == len(REVIEWER_ROLES)
    assert {task["state"] for task in tasks} == {COMPLETED}
    assert {task["agentId"] for task in tasks} == set(ROLE_AGENTS.values())
    assert all(task["attempts"] == 1 for task in tasks)

    assert result["review"]["findingCount"] == len(result["review"]["findings"])
    assert store.get_collab_run(project_id, run["runId"])["state"] == COMPLETED


def test_roles_can_be_a_subset_and_duplicates_are_ignored(env):
    service, store, _, project_id = env
    result = service.run_review(
        project_id,
        roles=[LITERATURE_REVIEWER, EVIDENCE_REVIEWER, LITERATURE_REVIEWER],
    )
    assert result["run"]["reviewerCount"] == 2
    tasks = store.list_collab_tasks(project_id, result["run"]["runId"])
    assert {task["role"] for task in tasks} == {
        LITERATURE_REVIEWER,
        EVIDENCE_REVIEWER,
    }


def test_unknown_role_is_rejected(env):
    service, store, _, project_id = env
    with pytest.raises(CollaborationError):
        service.run_review(project_id, roles=["chief-vibes-officer"])
    assert store.list_collab_runs(project_id) == []


def test_unknown_project_is_rejected(env):
    service, _, _, _ = env
    with pytest.raises(CollaborationError):
        service.run_review("prj_missing")


def test_failed_reviewer_is_retried_then_reported(env, monkeypatch):
    service, store, _, project_id = env
    original = service.engine.run_role
    calls = {"data": 0}

    def flaky(project_id_arg, role, snapshot=None):
        if role == DATA_REVIEWER:
            calls["data"] += 1
            raise RuntimeError("reviewer crashed")
        return original(project_id_arg, role, snapshot)

    monkeypatch.setattr(service.engine, "run_role", flaky)
    result = service.run_review(project_id, max_retries=1)

    assert calls["data"] == 2
    assert result["run"]["state"] == PARTIAL
    assert result["run"]["failedTasks"] == 1
    failed = [t for t in result["tasks"] if t["state"] == FAILED]
    assert len(failed) == 1
    assert failed[0]["role"] == DATA_REVIEWER
    assert failed[0]["attempts"] == 2
    assert "reviewer crashed" in failed[0]["error"]
    errors = [
        f
        for f in result["review"]["findings"]
        if f["category"] == "reviewer_error"
    ]
    assert len(errors) == 1
    assert errors[0]["severity"] == "critical"
    assert errors[0]["reviewer"] == DATA_REVIEWER


def test_reviewers_really_run_concurrently(env, monkeypatch):
    service, _, _, project_id = env
    original = service.engine.run_role
    barrier = threading.Barrier(len(REVIEWER_ROLES), timeout=5)

    def synchronized(project_id_arg, role, snapshot=None):
        barrier.wait()
        return original(project_id_arg, role, snapshot)

    monkeypatch.setattr(service.engine, "run_role", synchronized)
    started = time.perf_counter()
    result = service.run_review(project_id, max_workers=4)
    elapsed = time.perf_counter() - started
    assert result["run"]["state"] == COMPLETED
    assert elapsed < 5


def test_get_run_and_list_runs(env):
    service, _, _, project_id = env
    first = service.run_review(project_id)
    second = service.run_review(project_id)
    runs = service.list_runs(project_id)
    ids = {run["runId"] for run in runs}
    assert {first["run"]["runId"], second["run"]["runId"]} <= ids

    detail = service.get_run(project_id, first["run"]["runId"])
    assert detail["run"]["runId"] == first["run"]["runId"]
    assert len(detail["tasks"]) == len(REVIEWER_ROLES)
    assert detail["review"]["runId"] == first["review"]["runId"]


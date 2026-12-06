"""RC20 end-to-end research loop: real services, real SQLite, real DOCX export."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.collaboration import CollaborationService
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.quality_gate import QualityGateService
from runtime.thesis.research_loop import (
    BLOCKED,
    COMPLETED,
    STEPS,
    ResearchLoopError,
    ResearchLoopService,
)
from runtime.thesis.review_engine import ReviewEngine
from runtime.thesis.service import ThesisService


@pytest.fixture()
def env(scratch: Path):
    store = Store(scratch / "db")
    project = store.add_project("RC20 闭环", str(scratch / "ws"))
    project_id = project["project_id"]
    thesis = ThesisService(store)
    workspace = thesis.create(project_id, "端到端科研闭环", degree="postgraduate")
    graph = EvidenceGraphService(store)
    quality_gate = QualityGateService(store)
    collaboration = CollaborationService(store, graph, ReviewEngine(graph, store))
    loop = ResearchLoopService(store, graph, thesis, quality_gate, collaboration)
    try:
        yield loop, store, thesis, graph, project_id, workspace
    finally:
        store.close()


def _seed_full_project(store: Store, thesis: ThesisService, graph: EvidenceGraphService, project_id: str, workspace):
    # Literature: a real work record plus a search-history row.
    store.save_thesis_document(
        project_id,
        "work",
        "w1",
        {
            "title": "A real paper",
            "doi": "10.1000/real",
            "verification": "verified",
        },
    )
    store.add_search_record(
        project_id,
        "s1",
        query="catalyst",
        strategy="single",
        providers=["crossref"],
        result_count=1,
    )
    # Evidence graph.
    claim = graph.create_claim(
        project_id, "The catalyst increases the reaction rate by 25 percent."
    )
    source = graph.create_source(project_id, "pdf", title="Paper", doi="10.1000/real")
    evidence = graph.create_evidence(
        project_id, "The catalyst increases the reaction rate by 25 percent."
    )
    locator = graph.create_locator(project_id, source["source_id"], "page", page=4)
    graph.link_evidence_source(project_id, evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator(project_id, evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence(
        project_id, claim["claim_id"], evidence["evidence_id"], "support"
    )
    # Study design and analysis rows (real tables).
    store.conn.execute(
        "INSERT INTO study_designs (design_id, project_id, title, kind, created_at)"
        " VALUES (?,?,?,?,?)",
        ("dsg_1", project_id, "Quasi-experiment", "experimental", "2026-12-01T00:00:00Z"),
    )
    store.conn.execute(
        "INSERT INTO analysis_datasets"
        " (dataset_id, project_id, name, kind, path, sha256, rows_count, columns_json, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        ("dset_1", project_id, "runs.csv", "csv", "runs.csv", "a" * 64, 10, "[]", "2026-12-01T00:00:00Z"),
    )
    store.conn.execute(
        "INSERT INTO analysis_runs"
        " (run_id, project_id, dataset_id, code, code_sha256, status, result_json,"
        "  stdout, stderr, elapsed_ms, reproducibility_key, runner_version, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("arun_1", project_id, "dset_1", "print(1)", "b" * 64, "completed", "{}", "1", "", 5, "k", "1", "2026-12-01T00:00:00Z"),
    )
    store.conn.commit()
    # Thesis claim + written chapter so the quality gate can pass.
    thesis.add_claim(
        project_id,
        {
            "text": "The catalyst increases the reaction rate by 25 percent.",
            "sources": [
                {
                    "sourceId": source["source_id"],
                    "kind": "pdf",
                    "locator": "p.4",
                    "page": 4,
                    "quote": "increases the reaction rate by 25 percent",
                }
            ],
        },
    )
    for chapter in workspace["chapters"]:
        thesis.update_chapter(
            project_id,
            chapter["chapterId"],
            "本研究的正文内容，包含真实证据与引用。",
        )


def test_schema_v32_is_additive_and_idempotent(env):
    _, store, _, _, _, _ = env
    assert SCHEMA_VERSION >= 32
    assert store.schema_version == SCHEMA_VERSION
    assert store.migrate() == SCHEMA_VERSION
    tables = {
        row["name"]
        for row in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    assert {"research_loop_runs", "research_loop_steps"} <= tables


def test_full_loop_completes_and_exports_a_real_file(env):
    loop, store, thesis, graph, project_id, workspace = env
    _seed_full_project(store, thesis, graph, project_id, workspace)

    result = loop.start(project_id, topic="catalyst", paper_ref="paper.md")
    run = result["run"]
    assert run["state"] == COMPLETED, [
        (step["name"], step["state"], step["error"]) for step in result["steps"]
    ]
    assert run["stepCount"] == len(STEPS)
    assert run["completedSteps"] == len(STEPS)
    assert run["blockedSteps"] == 0 and run["failedSteps"] == 0
    assert [step["name"] for step in result["steps"]] == list(STEPS)
    assert {step["state"] for step in result["steps"]} == {COMPLETED}

    delivery = next(step for step in result["steps"] if step["name"] == "delivery")
    path = Path(delivery["detail"]["path"])
    assert path.is_file() and path.stat().st_size > 0
    assert delivery["detail"]["sha256"]
    assert delivery["detail"]["exists"] is True


def test_missing_inputs_are_blocked_not_fabricated(env):
    loop, _, _, _, project_id, _ = env
    result = loop.start(project_id)
    run = result["run"]
    assert run["state"] == "partial"
    steps = {step["name"]: step for step in result["steps"]}
    assert steps["literature"]["state"] == BLOCKED
    assert steps["evidence"]["state"] == BLOCKED
    assert steps["design"]["state"] == BLOCKED
    assert steps["analysis"]["state"] == BLOCKED
    assert steps["writing"]["state"] == BLOCKED
    assert steps["delivery"]["state"] == BLOCKED
    assert "no literature" in steps["literature"]["error"]
    assert "delivery is withheld" in steps["delivery"]["error"]
    assert run["blockedSteps"] >= 5


def test_resume_re_runs_only_unfinished_steps(env):
    loop, store, _, _, project_id, _ = env
    first = loop.start(project_id)
    run_id = first["run"]["runId"]

    store.save_thesis_document(
        project_id, "work", "w1", {"title": "Later paper", "doi": "10.1/x"}
    )
    resumed = loop.resume(project_id, run_id)
    steps = {step["name"]: step for step in resumed["steps"]}
    assert steps["literature"]["state"] == COMPLETED
    assert steps["design"]["state"] == BLOCKED
    assert resumed["run"]["state"] == "partial"


def test_unknown_project_and_format_are_rejected(env):
    loop, _, _, _, project_id, _ = env
    with pytest.raises(ResearchLoopError):
        loop.start("prj_missing")
    with pytest.raises(ResearchLoopError):
        loop.start(project_id, export_format="exe")


def test_run_history_is_persisted(env):
    loop, _, _, _, project_id, _ = env
    first = loop.start(project_id)
    second = loop.start(project_id)
    runs = loop.list_runs(project_id)
    ids = {run["runId"] for run in runs}
    assert {first["run"]["runId"], second["run"]["runId"]} <= ids
    detail = loop.get_run(project_id, first["run"]["runId"])
    assert detail["run"]["runId"] == first["run"]["runId"]
    assert len(detail["steps"]) == len(STEPS)


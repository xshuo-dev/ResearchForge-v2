"""RC9.1 + RC9.2 integration: research project lifecycle, plan and milestones (real DB)."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.project_manager import (
    PROJECT_ACTIVE,
    PROJECT_ARCHIVED,
    PROJECT_COMPLETED,
    PROJECT_PAUSED,
    ProjectError,
    ResearchProjectService,
)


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


def test_v19_migration_is_applied_and_idempotent(store: Store):
    assert SCHEMA_VERSION >= 19
    assert store.schema_version == SCHEMA_VERSION
    # Reopening an already-migrated database is a no-op, not a re-migration.
    fresh = Store(store.path)
    try:
        assert fresh.schema_version == SCHEMA_VERSION
    finally:
        fresh.close()


def test_multi_project_isolation(service: ResearchProjectService, store: Store, scratch: Path):
    a = service.create_project("Project A", str(scratch / "a"))
    b = service.create_project("Project B", str(scratch / "b"))
    assert a["project_id"] != b["project_id"]

    service.add_phase(a["project_id"], "A-Phase")
    service.add_milestone(a["project_id"], "A-Milestone")

    assert service.list_phases(a["project_id"]) and not service.list_phases(b["project_id"])
    assert service.list_milestones(a["project_id"]) and not service.list_milestones(b["project_id"])
    # Cross-project phase/milestone access is refused: the ids live under a different project.
    with pytest.raises(Exception):
        service.get_phase(b["project_id"], service.list_phases(a["project_id"])[0]["phase_id"])


def test_full_lifecycle_and_plan(service: ResearchProjectService, scratch: Path):
    project = service.create_project(
        "End-to-end", str(scratch / "e2e"), topic="catalysis", discipline="chemistry"
    )
    pid = project["project_id"]

    lit = service.add_phase(pid, "Literature", order_index=0)
    ana = service.add_phase(pid, "Analysis", order_index=1)
    reviewed = service.add_milestone(
        pid, "Reviewed literature", phase_id=lit["phase_id"], workflow_stage="literature"
    )
    service.add_milestone(pid, "Extracted evidence", phase_id=ana["phase_id"], workflow_stage="evidence")

    service.set_milestone_status(pid, reviewed["milestone_id"], "achieved")
    service.set_phase_status(pid, lit["phase_id"], "completed")

    plan = service.get_research_plan(pid)
    assert plan["status"] == PROJECT_ACTIVE
    assert [p["title"] for p in plan["phases"]] == ["Literature", "Analysis"]
    assert plan["phases"][0]["status"] == "completed"
    assert plan["phases"][0]["milestones"][0]["status"] == "achieved"

    # Lifecycle: pause -> active -> complete -> archive.
    service.set_project_status(pid, PROJECT_PAUSED)
    service.set_project_status(pid, PROJECT_ACTIVE)
    service.set_project_status(pid, PROJECT_COMPLETED)
    service.archive_project(pid)
    assert service.get_project(pid)["status"] == PROJECT_ARCHIVED


def test_archived_project_blocks_plan_writes_but_reads_remain(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Archived", str(scratch / "arch"))
    pid = project["project_id"]
    phase = service.add_phase(pid, "P")
    service.archive_project(pid)

    # Reads still work so the plan stays inspectable after archiving.
    assert service.list_phases(pid)[0]["phase_id"] == phase["phase_id"]
    assert service.get_research_plan(pid)["phases"]
    # But writes are refused.
    with pytest.raises(ProjectError):
        service.set_phase_status(pid, phase["phase_id"], "completed")
    with pytest.raises(ProjectError):
        service.set_milestone_status(pid, "msl_x", "achieved")


def test_milestone_workflow_stage_alignment_is_preserved(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Aligned", str(scratch / "align"))
    pid = project["project_id"]
    phase = service.add_phase(pid, "Research")
    ms = service.add_milestone(pid, "Workflow-backed", phase_id=phase["phase_id"], workflow_stage="review")
    stored = service.get_milestone(pid, ms["milestone_id"])
    assert stored["workflow_stage"] == "review"
    assert stored["phase_id"] == phase["phase_id"]


def test_plan_requires_existing_project(service: ResearchProjectService):
    with pytest.raises(Exception):
        service.list_phases("prj_missing")
    with pytest.raises(Exception):
        service.list_milestones("prj_missing")
    with pytest.raises(Exception):
        service.get_research_plan("prj_missing")


# ---------------------------------------------------------------- RC9.3 collection / KB
def test_collection_and_knowledge_base_over_real_evidence(store: Store, scratch: Path):
    from runtime.thesis.evidence_graph import EvidenceGraphService

    graph = EvidenceGraphService(store)
    service = ResearchProjectService(store, graph=graph)
    project = service.create_project("KB e2e", str(scratch / "kb-e2e"))
    pid = project["project_id"]

    verified_src = graph.create_source(pid, "pdf", title="Verified paper", doi="10.9/verify")
    graph.set_source_doi_verification(pid, verified_src["source_id"], True, provider="crossref")
    unverified_src = graph.create_source(pid, "pdf", title="Unverified paper", doi="10.9/unver")

    service.collect_source(pid, graph.get_source(pid, verified_src["source_id"]))
    service.collect_source(pid, graph.get_source(pid, unverified_src["source_id"]))

    kb = service.get_knowledge_base(pid)
    assert kb["itemCount"] == 2
    assert kb["boundToEvidenceCount"] == 2
    assert kb["verifiedCount"] == 1
    states = {
        it["linked"]["verificationState"] for it in kb["items"] if it["linked"].get("sourceId")
    }
    assert states == {"verified", "unverified"}


def test_collection_isolated_per_project(store: Store, scratch: Path):
    from runtime.thesis.evidence_graph import EvidenceGraphService

    graph = EvidenceGraphService(store)
    service = ResearchProjectService(store, graph=graph)
    a = service.create_project("A", str(scratch / "ca"))["project_id"]
    b = service.create_project("B", str(scratch / "cb"))["project_id"]

    service.add_to_collection(a, title="Paper in A", doi="10.1/shared")
    # Same DOI under a different project is a distinct collection item.
    service.add_to_collection(b, title="Paper in B", doi="10.1/shared")
    assert service.list_collection(a) != service.list_collection(b)
    assert len(service.list_collection(a)) == 1
    assert len(service.list_collection(b)) == 1


def test_collected_item_does_not_fabricate_verification(store: Store, scratch: Path):
    from runtime.thesis.evidence_graph import EvidenceGraphService

    graph = EvidenceGraphService(store)
    service = ResearchProjectService(store, graph=graph)
    pid = service.create_project("No fake verify", str(scratch / "fake"))["project_id"]
    # An unverified source collected into the KB must stay unverified.
    src = graph.create_source(pid, "pdf", title="Unverified", doi="10.9/nv")
    item = service.collect_source(pid, graph.get_source(pid, src["source_id"]))
    assert item["verification_state"] == "unverified"
    kb = service.get_knowledge_base(pid)
    assert kb["verifiedCount"] == 0


# ---------------------------------------------------------------- RC9.4 log + progress
def test_research_log_is_append_only(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Log e2e", str(scratch / "log"))
    pid = project["project_id"]
    service.add_log_entry(pid, "plan", message="planned", detail={"tasks": 3})
    service.add_log_entry(pid, "review", message="reviewed")
    logs = service.list_logs(pid)
    assert len(logs) == 2
    assert [entry["event"] for entry in logs] == ["plan", "review"]
    assert logs[0]["detail"] == {"tasks": 3}


def test_progress_aggregates_real_pipeline(service: ResearchProjectService, store: Store, scratch: Path):
    project = service.create_project("Progress e2e", str(scratch / "progress"))
    pid = project["project_id"]

    phase = service.add_phase(pid, "Research")
    m1 = service.add_milestone(pid, "M1", phase_id=phase["phase_id"])
    service.add_milestone(pid, "M2", phase_id=phase["phase_id"])
    service.set_milestone_status(pid, m1["milestone_id"], "achieved")
    service.add_log_entry(pid, "research", message="started")

    # Real RC7 workflow step rows + RC5 tasks.
    with store.conn:
        store.conn.execute(
            "INSERT INTO workflow_steps (step_id, run_id, project_id, stage, state, attempts)"
            " VALUES ('s1', 'r1', ?, 'plan', 'completed', 1)",
            (pid,),
        )
        store.conn.execute(
            "INSERT INTO workflow_steps (step_id, run_id, project_id, stage, state, attempts)"
            " VALUES ('s2', 'r1', ?, 'pdf', 'completed', 1)",
            (pid,),
        )
        store.conn.execute(
            "INSERT INTO tasks (task_id, project_id, title, state, kind, created_at, updated_at)"
            " VALUES ('t1', ?, 'task', 'completed', 'research', ?, ?)",
            (pid, "2026-11-26T00:00:00+00:00", "2026-11-26T00:00:00+00:00"),
        )

    progress = service.get_progress(pid)
    assert progress["milestones"] == {"total": 2, "achieved": 1}
    assert progress["logs"] == 1
    assert progress["workflow"]["stageCount"] == 2
    assert progress["workflow"]["stages"]["plan"]["state"] == "completed"
    assert progress["tasks"]["total"] == 1
    assert progress["tasks"]["byState"]["completed"] == 1


def test_progress_is_honest_without_records(service: ResearchProjectService, scratch: Path):
    project = service.create_project("No records", str(scratch / "nore"))
    progress = service.get_progress(project["project_id"])
    assert progress["workflow"]["stageCount"] == 0
    assert progress["evidence"] == {"claims": 0, "evidence": 0, "sources": 0}
    assert progress["revision"] == {"runs": 0, "versions": 0}


# ---------------------------------------------------------------- RC9.5 export/import/snapshot
def test_export_import_round_trip_preserves_state(service: ResearchProjectService, scratch: Path):
    source = service.create_project("Round trip", str(scratch / "src"), topic="t", discipline="chem")
    pid = source["project_id"]
    phase = service.add_phase(pid, "Lit", order_index=0)
    service.add_milestone(pid, "M1", phase_id=phase["phase_id"], workflow_stage="literature")
    service.add_milestone(pid, "M2", phase_id=phase["phase_id"], workflow_stage="evidence")
    service.add_to_collection(pid, title="Paper A", doi="10.1/A")
    service.add_to_collection(pid, title="Paper B", doi="10.1/B")
    service.add_log_entry(pid, "plan", message="planned")
    service.add_log_entry(pid, "review", message="reviewed")

    payload = service.export_project(pid)
    imported = service.import_project(payload, root=str(scratch / "dst"))
    new_pid = imported["project_id"]

    assert imported["topic"] == "t"
    assert imported["discipline"] == "chem"
    assert len(service.list_phases(new_pid)) == 1
    assert len(service.list_milestones(new_pid)) == 2
    assert len(service.list_collection(new_pid)) == 2
    assert len(service.list_logs(new_pid)) == 2
    # The milestones keep their workflow-stage alignment.
    stages = {m["workflow_stage"] for m in service.list_milestones(new_pid)}
    assert stages == {"literature", "evidence"}


def test_snapshot_restores_full_project_state(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Snapshot e2e", str(scratch / "snap"))
    pid = project["project_id"]
    phase = service.add_phase(pid, "Lit", order_index=0)
    service.add_milestone(pid, "M1", phase_id=phase["phase_id"])
    service.add_to_collection(pid, title="Paper", doi="10.1/X")
    service.add_log_entry(pid, "plan", message="planned")
    snapshot = service.create_snapshot(pid, label="checkpoint")

    # Simulate a later session mutating the project.
    service.add_phase(pid, "Analysis", order_index=1)
    service.add_milestone(pid, "M2")
    service.remove_from_collection(pid, service.list_collection(pid)[0]["item_id"])

    # Restore from the snapshot: the state matches what was captured.
    service.restore_snapshot(pid, snapshot["snapshot_id"])
    assert len(service.list_phases(pid)) == 1
    assert len(service.list_milestones(pid)) == 1
    assert len(service.list_collection(pid)) == 1
    assert len(service.list_logs(pid)) == 1


def test_import_does_not_duplicate_project_on_second_import(service: ResearchProjectService, scratch: Path):
    source = service.create_project("Dup import", str(scratch / "src"))
    payload = service.export_project(source["project_id"])
    first = service.import_project(payload, root=str(scratch / "d1"))
    second = service.import_project(payload, root=str(scratch / "d2"))
    assert first["project_id"] != second["project_id"]
    assert len(service.list_projects()) == 3  # source + first + second


def test_versions_view_reflects_rc8_revisions(service: ResearchProjectService, store: Store, scratch: Path):
    project = service.create_project("Versions e2e", str(scratch / "ver"))
    pid = project["project_id"]
    with store.conn:
        for vid, idx, parent in [("rvv_1", 0, ""), ("rvv_2", 1, "rvv_1"), ("rvv_3", 2, "rvv_2")]:
            store.conn.execute(
                "INSERT INTO revision_versions (version_id, run_id, project_id, content_sha256,"
                " content, version_index, parent_version_id, created_at)"
                " VALUES (?, 'rev_1', ?, 'h', 'c', ?, ?, ?)",
                (vid, pid, idx, parent, "2026-11-26T00:00:00+00:00"),
            )
    versions = service.list_versions(pid)
    assert [v["version_index"] for v in versions] == [0, 1, 2]
    assert versions[-1]["parent_version_id"] == "rvv_2"

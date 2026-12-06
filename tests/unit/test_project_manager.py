"""RC9.1 + RC9.2: Research Project Management unit tests (offline, deterministic, real DB)."""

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


def _root(scratch: Path, name: str = "p") -> str:
    d = scratch / name
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def test_schema_version_at_or_after_19(store: Store):
    # RC9.1 introduced v19; RC9.3 added v20 additively. The store must be at least v19 and
    # the v19 project tables must be present, regardless of how far the schema has advanced.
    assert SCHEMA_VERSION >= 19
    assert store.schema_version == SCHEMA_VERSION
    tables = {
        row["name"]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert {"project_phases", "project_milestones", "project_collection_items"} <= tables


# ---------------------------------------------------------------- RC9.1 project
def test_create_project_persists_metadata(service: ResearchProjectService, scratch: Path):
    project = service.create_project(
        "Catalyst study",
        _root(scratch, "catalyst"),
        topic="catalysis",
        description="rate study",
        discipline="chemistry",
    )
    assert project["project_id"].startswith("prj_")
    assert project["name"] == "Catalyst study"
    assert project["topic"] == "catalysis"
    assert project["discipline"] == "chemistry"
    assert project["status"] == PROJECT_ACTIVE
    # The row is really in the database, not just in the returned dict.
    stored = service.get_project(project["project_id"])
    assert stored["description"] == "rate study"


def test_create_project_requires_name_and_root(service: ResearchProjectService, scratch: Path):
    with pytest.raises(ProjectError):
        service.create_project("  ", _root(scratch, "x"))
    with pytest.raises(ProjectError):
        service.create_project("Name", "  ")


def test_update_project_metadata(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Old", _root(scratch, "u"))
    updated = service.update_project(
        project["project_id"], name="Renamed", topic="New topic", discipline="physics"
    )
    assert updated["name"] == "Renamed"
    assert updated["topic"] == "New topic"
    assert updated["discipline"] == "physics"
    assert service.get_project(project["project_id"])["name"] == "Renamed"


def test_update_project_rejects_blank_name(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Keep", _root(scratch, "u2"))
    with pytest.raises(ProjectError):
        service.update_project(project["project_id"], name="   ")


def test_status_state_machine_legal_and_illegal(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Lifecycle", _root(scratch, "lc"))
    pid = project["project_id"]

    paused = service.set_project_status(pid, PROJECT_PAUSED)
    assert paused["status"] == PROJECT_PAUSED
    service.set_project_status(pid, PROJECT_ACTIVE)
    completed = service.set_project_status(pid, PROJECT_COMPLETED)
    assert completed["status"] == PROJECT_COMPLETED
    assert completed["completed_at"] != ""

    # completed -> active (reopening a completed project) is illegal.
    with pytest.raises(ProjectError):
        service.set_project_status(pid, PROJECT_ACTIVE)
    with pytest.raises(ProjectError):
        service.set_project_status(pid, PROJECT_PAUSED)


def test_status_rejects_unknown(service: ResearchProjectService, scratch: Path):
    project = service.create_project("X", _root(scratch, "x2"))
    with pytest.raises(ProjectError):
        service.set_project_status(project["project_id"], "nonsense")


def test_archived_project_refuses_writes(service: ResearchProjectService, scratch: Path):
    project = service.create_project("To archive", _root(scratch, "arch"))
    pid = project["project_id"]
    service.archive_project(pid)
    assert service.get_project(pid)["status"] == PROJECT_ARCHIVED

    with pytest.raises(ProjectError):
        service.update_project(pid, name="Nope")
    with pytest.raises(ProjectError):
        service.add_phase(pid, "Phase")
    with pytest.raises(ProjectError):
        service.add_milestone(pid, "Milestone")


def test_archived_project_can_be_reopened(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Reopen", _root(scratch, "re"))
    pid = project["project_id"]
    service.archive_project(pid)
    reopened = service.set_project_status(pid, PROJECT_ACTIVE)
    assert reopened["status"] == PROJECT_ACTIVE
    # Once reopened, writes are allowed again.
    assert service.add_phase(pid, "P")["phase_id"]


def test_unknown_project_raises(service: ResearchProjectService):
    with pytest.raises(Exception):
        service.get_project("prj_does_not_exist")


# ---------------------------------------------------------------- RC9.2 plan/milestones
def test_add_and_list_phases(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Plan", _root(scratch, "plan"))
    p1 = service.add_phase(project["project_id"], "Literature", order_index=0)
    p2 = service.add_phase(project["project_id"], "Analysis", order_index=1)
    phases = service.list_phases(project["project_id"])
    assert [p["phase_id"] for p in phases] == [p1["phase_id"], p2["phase_id"]]
    assert phases[0]["status"] == "pending"


def test_add_phase_requires_title(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Plan2", _root(scratch, "plan2"))
    with pytest.raises(ProjectError):
        service.add_phase(project["project_id"], "  ")


def test_phase_status_transition(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Plan3", _root(scratch, "plan3"))
    phase = service.add_phase(project["project_id"], "Do")
    moved = service.set_phase_status(project["project_id"], phase["phase_id"], "completed")
    assert moved["status"] == "completed"
    with pytest.raises(ProjectError):
        service.set_phase_status(project["project_id"], phase["phase_id"], "bogus")


def test_milestone_binds_to_real_phase(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Ms", _root(scratch, "ms"))
    pid = project["project_id"]
    phase = service.add_phase(pid, "Phase A")
    ms = service.add_milestone(pid, "Done intro", phase_id=phase["phase_id"], workflow_stage="plan")
    assert ms["phase_id"] == phase["phase_id"]
    assert ms["workflow_stage"] == "plan"
    assert ms["status"] == "pending"
    assert ms["depends_on"] == []


def test_milestone_rejects_dangling_phase(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Ms2", _root(scratch, "ms2"))
    with pytest.raises(Exception):
        service.add_milestone(project["project_id"], "M", phase_id="phs_missing")


def test_milestone_requires_title(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Ms3", _root(scratch, "ms3"))
    with pytest.raises(ProjectError):
        service.add_milestone(project["project_id"], "")


def test_milestone_status_and_achievement_timestamp(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Ms4", _root(scratch, "ms4"))
    pid = project["project_id"]
    ms = service.add_milestone(pid, "Ship it")
    achieved = service.set_milestone_status(pid, ms["milestone_id"], "achieved")
    assert achieved["status"] == "achieved"
    assert achieved["achieved_at"] != ""
    assert service.get_milestone(pid, ms["milestone_id"])["achieved_at"] != ""
    with pytest.raises(ProjectError):
        service.set_milestone_status(pid, ms["milestone_id"], "nope")


def test_research_plan_nests_milestones(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Full", _root(scratch, "full"))
    pid = project["project_id"]
    p1 = service.add_phase(pid, "One", order_index=0)
    service.add_phase(pid, "Two", order_index=1)
    service.add_milestone(pid, "M in one", phase_id=p1["phase_id"])
    service.add_milestone(pid, "M unassigned")

    plan = service.get_research_plan(pid)
    assert plan["projectId"] == pid
    assert [p["title"] for p in plan["phases"]] == ["One", "Two"]
    assert len(plan["phases"][0]["milestones"]) == 1
    assert plan["phases"][1]["milestones"] == []
    assert len(plan["unassignedMilestones"]) == 1


def test_legacy_project_rows_keep_defaults(store: Store):
    """A project row created before RC9 keeps working with safe lifecycle defaults."""

    legacy = store.add_project("Legacy RC1 project", "/tmp/legacy")
    project = ResearchProjectService(store).get_project(legacy["project_id"])
    assert project["status"] == PROJECT_ACTIVE
    assert project["topic"] == ""
    assert project["completed_at"] == ""
    # And it can still transition through the new state machine.
    assert ResearchProjectService(store).set_project_status(
        legacy["project_id"], PROJECT_COMPLETED
    )["status"] == PROJECT_COMPLETED


# ---------------------------------------------------------------- RC9.3 collection
def test_add_collection_item_persists(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Coll", _root(scratch, "coll"))
    item = service.add_to_collection(
        project["project_id"], title="A Study", doi="10.1/X", authors=["Author A"], tags=["key"]
    )
    assert item["item_id"].startswith("col_")
    assert item["doi_normalized"] == "10.1/x"
    assert item["authors"] == ["Author A"]
    assert item["tags"] == ["key"]
    # Really stored.
    stored = service.get_collection_item(project["project_id"], item["item_id"])
    assert stored["title"] == "A Study"
    assert service.list_collection(project["project_id"])


def test_collection_dedup_by_doi(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Dedup", _root(scratch, "dedup"))
    pid = project["project_id"]
    a = service.add_to_collection(pid, title="Original", doi="10.1/ABC")
    b = service.add_to_collection(pid, title="Different", doi="https://doi.org/10.1/abc")
    assert a["item_id"] == b["item_id"]
    assert len(service.list_collection(pid)) == 1


def test_collection_dedup_by_title_when_no_doi(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Dedup2", _root(scratch, "dedup2"))
    pid = project["project_id"]
    a = service.add_to_collection(pid, title="The  Catalyst  Study.")
    b = service.add_to_collection(pid, title="the catalyst study")
    assert a["item_id"] == b["item_id"]
    assert len(service.list_collection(pid)) == 1


def test_doi_takes_precedence_over_title_for_dedup(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Prec", _root(scratch, "prec"))
    pid = project["project_id"]
    a = service.add_to_collection(pid, title="Same Title", doi="10.1/A")
    b = service.add_to_collection(pid, title="Same Title", doi="10.1/B")
    # Same title but different DOI: distinct items (DOI is the stronger key).
    assert a["item_id"] != b["item_id"]
    assert len(service.list_collection(pid)) == 2


def test_collection_rejects_empty(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Empty", _root(scratch, "empty"))
    with pytest.raises(ProjectError):
        service.add_to_collection(project["project_id"], title="  ")


def test_collection_tags_and_remove(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Tags", _root(scratch, "tags"))
    pid = project["project_id"]
    item = service.add_to_collection(pid, title="T")
    tagged = service.set_collection_tags(pid, item["item_id"], ["new", "tag"])
    assert tagged["tags"] == ["new", "tag"]
    service.remove_from_collection(pid, item["item_id"])
    assert service.list_collection(pid) == []
    with pytest.raises(Exception):
        service.get_collection_item(pid, item["item_id"])


def test_collection_requires_real_project(service: ResearchProjectService):
    with pytest.raises(Exception):
        service.list_collection("prj_missing")
    with pytest.raises(Exception):
        service.get_knowledge_base("prj_missing")


def test_knowledge_base_counts_and_link(store: Store, scratch: Path):
    """Knowledge base joins collected items to real evidence sources, mirroring real state."""

    from runtime.thesis.evidence_graph import EvidenceGraphService

    graph = EvidenceGraphService(store)
    service = ResearchProjectService(store, graph=graph)
    project = service.create_project("KB", str(scratch / "kb"))
    pid = project["project_id"]

    verified_src = graph.create_source(pid, "pdf", title="Verified", doi="10.9/v")
    graph.set_source_doi_verification(pid, verified_src["source_id"], True, provider="crossref")
    unverified_src = graph.create_source(pid, "pdf", title="Unverified", doi="10.9/u")

    service.collect_source(pid, graph.get_source(pid, verified_src["source_id"]))
    service.collect_source(pid, graph.get_source(pid, unverified_src["source_id"]))
    service.add_to_collection(pid, title="Note without source")

    kb = service.get_knowledge_base(pid)
    assert kb["itemCount"] == 3
    assert kb["boundToEvidenceCount"] == 2
    assert kb["verifiedCount"] == 1

    by_source = {
        it["linked"].get("sourceId"): it["linked"]
        for it in kb["items"] if it["linked"].get("sourceId")
    }
    assert by_source[verified_src["source_id"]]["verificationState"] == "verified"
    assert by_source[unverified_src["source_id"]]["verificationState"] == "unverified"


def test_knowledge_base_reports_unverified_without_graph(service: ResearchProjectService, scratch: Path):
    # Service without a graph: collection items still list, bound items report honestly.
    project = service.create_project("KB2", _root(scratch, "kb2"))
    pid = project["project_id"]
    item = service.add_to_collection(pid, title="X", source_id="src_dangling")
    kb = service.get_knowledge_base(pid)
    assert kb["itemCount"] == 1
    # No graph attached, so the dangling source id is reported as unverified, not fabricated.
    assert kb["items"][0]["linked"]["verificationState"] == "unverified"
    assert kb["items"][0]["linked"].get("linked") is False


# ---------------------------------------------------------------- RC9.4 log + progress
def test_add_and_list_research_log(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Log", _root(scratch, "log"))
    pid = project["project_id"]
    entry = service.add_log_entry(pid, "research", message="started", detail={"stage": "plan"})
    assert entry["event"] == "research"
    assert entry["detail"] == {"stage": "plan"}
    assert service.list_logs(pid)[0]["message"] == "started"
    # Log is append-only: a second entry coexists.
    service.add_log_entry(pid, "review", message="review done")
    assert len(service.list_logs(pid)) == 2


def test_log_entry_requires_event(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Log2", _root(scratch, "log2"))
    with pytest.raises(ProjectError):
        service.add_log_entry(project["project_id"], "  ")


def test_log_entry_rejected_for_archived_project(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Log3", _root(scratch, "log3"))
    pid = project["project_id"]
    service.archive_project(pid)
    with pytest.raises(ProjectError):
        service.add_log_entry(pid, "research")


def test_progress_is_zero_for_empty_project(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Empty progress", _root(scratch, "ep"))
    progress = service.get_progress(project["project_id"])
    assert progress["workflow"]["stageCount"] == 0
    assert progress["milestones"] == {"total": 0, "achieved": 0}
    assert progress["tasks"]["total"] == 0
    assert progress["review"]["runs"] == 0
    assert progress["quality"]["runs"] == 0
    assert progress["revision"]["versions"] == 0
    assert progress["logs"] == 0


def test_progress_counts_real_milestones_and_logs(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Progress", _root(scratch, "progress"))
    pid = project["project_id"]
    phase = service.add_phase(pid, "Lit")
    m1 = service.add_milestone(pid, "M1", phase_id=phase["phase_id"])
    service.add_milestone(pid, "M2", phase_id=phase["phase_id"])
    service.set_milestone_status(pid, m1["milestone_id"], "achieved")
    service.add_log_entry(pid, "research", message="did work")

    progress = service.get_progress(pid)
    assert progress["milestones"] == {"total": 2, "achieved": 1}
    assert progress["logs"] == 1
    assert progress["tasks"]["total"] == 0


def test_progress_reports_failed_workflow_stage(store: Store, service: ResearchProjectService, scratch: Path):
    """A workflow stage with a failed step is reported as failed, never upgraded to completed."""

    project = service.create_project("WF progress", _root(scratch, "wf"))
    pid = project["project_id"]
    with store.conn:
        store.conn.execute(
            "INSERT INTO workflow_steps (step_id, run_id, project_id, stage, state)"
            " VALUES ('s1', 'r1', ?, 'plan', 'completed')",
            (pid,),
        )
        store.conn.execute(
            "INSERT INTO workflow_steps (step_id, run_id, project_id, stage, state)"
            " VALUES ('s2', 'r1', ?, 'review', 'failed')",
            (pid,),
        )
        store.conn.execute(
            "INSERT INTO workflow_steps (step_id, run_id, project_id, stage, state)"
            " VALUES ('s3', 'r1', ?, 'review', 'completed')",
            (pid,),
        )
    progress = service.get_progress(pid)
    assert progress["workflow"]["stageCount"] == 2
    assert progress["workflow"]["stages"]["plan"]["state"] == "completed"
    assert progress["workflow"]["stages"]["review"]["state"] == "failed"


def test_progress_reflects_real_review_and_quality_records(store: Store, service: ResearchProjectService, scratch: Path):
    project = service.create_project("RQ progress", _root(scratch, "rq"))
    pid = project["project_id"]
    with store.conn:
        store.conn.execute(
            "INSERT INTO review_runs (run_id, project_id, paper_ref, state, reviewer_count,"
            " finding_count, conflict_count, created_at) VALUES ('rv1', ?, 'paper.md', 'completed', 5, 2, 0, ?)",
            (pid, "2026-11-26T00:00:00+00:00"),
        )
        store.conn.execute(
            "INSERT INTO review_findings (finding_id, run_id, project_id, reviewer, category,"
            " severity, message, created_at)"
            " VALUES ('f1', 'rv1', ?, 'lit', 'assertion_not_established', 'major', 'msg', ?)",
            (pid, "2026-11-26T00:00:00+00:00"),
        )
        store.conn.execute(
            "INSERT INTO quality_runs (run_id, project_id, paper_ref, overall_risk, computable_score,"
            " created_at) VALUES ('q1', ?, 'revised', 'low', 80.0, ?)",
            (pid, "2026-11-26T00:00:00+00:00"),
        )
    progress = service.get_progress(pid)
    assert progress["review"]["runs"] == 1
    assert progress["review"]["findings"] == 1
    assert progress["quality"]["runs"] == 1


# ---------------------------------------------------------------- RC9.5 export/import/snapshot
def test_export_project_contains_management_state(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Export", _root(scratch, "exp"), topic="t")
    pid = project["project_id"]
    phase = service.add_phase(pid, "Lit", order_index=0)
    service.add_milestone(pid, "M1", phase_id=phase["phase_id"], workflow_stage="literature")
    service.add_to_collection(pid, title="Paper", doi="10.1/X")
    service.add_log_entry(pid, "plan", message="planned")

    payload = service.export_project(pid)
    assert payload["format"] == "rf.project.v1"
    assert payload["project"]["project_id"] == pid
    assert payload["project"]["topic"] == "t"
    assert len(payload["phases"]) == 1
    assert len(payload["milestones"]) == 1
    assert len(payload["collection"]) == 1
    assert len(payload["logs"]) == 1
    assert payload["content_sha256"]


def test_import_project_creates_new_project(service: ResearchProjectService, scratch: Path):
    source = service.create_project("Source", _root(scratch, "src"), topic="chem")
    pid = source["project_id"]
    phase = service.add_phase(pid, "Lit", order_index=0)
    service.add_milestone(pid, "M1", phase_id=phase["phase_id"])
    service.add_to_collection(pid, title="Paper", doi="10.1/X")
    service.add_log_entry(pid, "plan", message="planned")
    payload = service.export_project(pid)

    imported = service.import_project(payload, root=str(scratch / "dst"))
    assert imported["project_id"] != pid
    assert imported["name"] == "Source"
    assert imported["topic"] == "chem"
    assert len(service.list_phases(imported["project_id"])) == 1
    assert len(service.list_milestones(imported["project_id"])) == 1
    assert len(service.list_collection(imported["project_id"])) == 1
    assert len(service.list_logs(imported["project_id"])) == 1


def test_import_rejects_tampered_payload(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Tamper", _root(scratch, "tam"))
    payload = service.export_project(project["project_id"])
    tampered = dict(payload)
    tampered["phases"] = [{"phase_id": "x", "title": "added"}]
    with pytest.raises(ProjectError):
        service.import_project(tampered, root=str(scratch / "x"))


def test_import_rejects_unknown_format(service: ResearchProjectService, scratch: Path):
    with pytest.raises(ProjectError):
        service.import_project({"format": "other.v9", "content_sha256": "x"}, root=str(scratch / "y"))


def test_import_requires_existing_target_without_overwrite(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Target", _root(scratch, "tgt"))
    other = service.create_project("Other", _root(scratch, "oth"))
    payload = service.export_project(project["project_id"])
    # Target exists and overwrite is not set -> refused.
    with pytest.raises(ProjectError):
        service.import_project(payload, new_project_id=other["project_id"])
    # With overwrite it succeeds.
    imported = service.import_project(
        payload, new_project_id=other["project_id"], overwrite=True
    )
    assert imported["project_id"] == other["project_id"]
    assert imported["name"] == "Target"


def test_import_requires_root_for_new_project(service: ResearchProjectService):
    with pytest.raises(ProjectError):
        service.import_project({"format": "rf.project.v1", "content_sha256": "deadbeef"})


def test_snapshot_and_restore(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Snapshot", _root(scratch, "snap"))
    pid = project["project_id"]
    service.add_phase(pid, "Lit", order_index=0)
    snapshot = service.create_snapshot(pid, label="checkpoint")
    assert snapshot["snapshot_for"] == "checkpoint"
    assert snapshot["content_sha256"]
    assert service.list_snapshots(pid)[0]["snapshot_id"] == snapshot["snapshot_id"]

    # Mutate, then restore from the snapshot.
    service.add_phase(pid, "Extra")
    assert len(service.list_phases(pid)) == 2
    service.restore_snapshot(pid, snapshot["snapshot_id"])
    assert len(service.list_phases(pid)) == 1


def test_restore_rejects_unknown_snapshot(service: ResearchProjectService, scratch: Path):
    project = service.create_project("Restore missing", _root(scratch, "rs"))
    with pytest.raises(Exception):
        service.restore_snapshot(project["project_id"], "snp_missing")


def test_list_versions_reads_rc8_revision_versions(service: ResearchProjectService, store: Store, scratch: Path):
    """The project version view reflects RC8's real revision_versions (read-only aggregation)."""

    project = service.create_project("Versions", _root(scratch, "ver"))
    pid = project["project_id"]
    with store.conn:
        store.conn.execute(
            "INSERT INTO revision_versions (version_id, run_id, project_id, content_sha256,"
            " content, version_index, parent_version_id, created_at)"
            " VALUES ('rvv_1', 'rev_1', ?, 'h1', 'c1', 0, '', ?)",
            (pid, "2026-11-26T00:00:00+00:00"),
        )
        store.conn.execute(
            "INSERT INTO revision_versions (version_id, run_id, project_id, content_sha256,"
            " content, version_index, parent_version_id, created_at)"
            " VALUES ('rvv_2', 'rev_1', ?, 'h2', 'c2', 1, 'rvv_1', ?)",
            (pid, "2026-11-26T00:00:00+00:00"),
        )
    versions = service.list_versions(pid)
    assert [v["version_id"] for v in versions] == ["rvv_1", "rvv_2"]
    assert versions[1]["parent_version_id"] == "rvv_1"

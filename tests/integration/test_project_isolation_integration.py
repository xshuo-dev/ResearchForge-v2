"""RC9.6: project-level access boundary and cross-project isolation (real DB).

Verifies that project, phase, milestone, collection, log and snapshot data is scoped by
``project_id`` and that cross-project access is refused - never silently returning another
project's data. Uses real SQLite operations.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import Store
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


def _make_project(service: ResearchProjectService, scratch: Path, name: str) -> str:
    return service.create_project(name, str(scratch / name))["project_id"]


def _seed(service: ResearchProjectService, pid: str):
    phase = service.add_phase(pid, "Lit", order_index=0)
    milestone = service.add_milestone(pid, "M1", phase_id=phase["phase_id"])
    item = service.add_to_collection(pid, title="Paper", doi="10.1/X")
    service.add_log_entry(pid, "plan", message="planned")
    return phase, milestone, item


def test_phases_are_isolated(service: ResearchProjectService, scratch: Path):
    a = _make_project(service, scratch, "a")
    b = _make_project(service, scratch, "b")
    phase_a, _, _ = _seed(service, a)

    assert len(service.list_phases(a)) == 1
    assert service.list_phases(b) == []
    # Cross-project phase access is refused.
    with pytest.raises(Exception):
        service.get_phase(b, phase_a["phase_id"])
    with pytest.raises(Exception):
        service.set_phase_status(b, phase_a["phase_id"], "completed")


def test_milestones_are_isolated(service: ResearchProjectService, scratch: Path):
    a = _make_project(service, scratch, "a")
    b = _make_project(service, scratch, "b")
    _, milestone_a, _ = _seed(service, a)

    assert len(service.list_milestones(a)) == 1
    assert service.list_milestones(b) == []
    with pytest.raises(Exception):
        service.get_milestone(b, milestone_a["milestone_id"])
    with pytest.raises(Exception):
        service.set_milestone_status(b, milestone_a["milestone_id"], "achieved")


def test_collection_is_isolated(service: ResearchProjectService, scratch: Path):
    a = _make_project(service, scratch, "a")
    b = _make_project(service, scratch, "b")
    _, _, item_a = _seed(service, a)

    assert len(service.list_collection(a)) == 1
    assert service.list_collection(b) == []
    with pytest.raises(Exception):
        service.get_collection_item(b, item_a["item_id"])
    with pytest.raises(Exception):
        service.set_collection_tags(b, item_a["item_id"], ["x"])
    with pytest.raises(Exception):
        service.remove_from_collection(b, item_a["item_id"])


def test_research_log_is_isolated(service: ResearchProjectService, scratch: Path):
    a = _make_project(service, scratch, "a")
    b = _make_project(service, scratch, "b")
    _seed(service, a)

    assert len(service.list_logs(a)) == 1
    assert service.list_logs(b) == []
    # progress aggregates only the requested project's records.
    progress_b = service.get_progress(b)
    assert progress_b["logs"] == 0
    assert progress_b["workflow"]["stageCount"] == 0


def test_snapshots_are_isolated(service: ResearchProjectService, scratch: Path):
    a = _make_project(service, scratch, "a")
    b = _make_project(service, scratch, "b")
    _seed(service, a)
    snap = service.create_snapshot(a, label="checkpoint")

    assert len(service.list_snapshots(a)) == 1
    assert service.list_snapshots(b) == []
    with pytest.raises(Exception):
        service.restore_snapshot(b, snap["snapshot_id"])


def test_export_import_scoped_to_target_project(service: ResearchProjectService, scratch: Path):
    a = _make_project(service, scratch, "a")
    _seed(service, a)
    payload = service.export_project(a)

    imported = service.import_project(payload, root=str(scratch / "dst"))
    assert imported["project_id"] != a
    # The imported project has its own scoped state, not a shared reference to A's rows.
    assert len(service.list_phases(imported["project_id"])) == 1
    assert len(service.list_phases(a)) == 1
    # Importing into an existing project requires overwrite and never silently merges.
    with pytest.raises(ProjectError):
        service.import_project(payload, new_project_id=a)


def test_all_read_views_reject_unknown_project(service: ResearchProjectService):
    for read in (
        lambda: service.list_phases("prj_missing"),
        lambda: service.list_milestones("prj_missing"),
        lambda: service.list_collection("prj_missing"),
        lambda: service.list_logs("prj_missing"),
        lambda: service.list_snapshots("prj_missing"),
        lambda: service.list_versions("prj_missing"),
        lambda: service.get_knowledge_base("prj_missing"),
        lambda: service.get_research_plan("prj_missing"),
        lambda: service.get_progress("prj_missing"),
    ):
        with pytest.raises(Exception):
            read()

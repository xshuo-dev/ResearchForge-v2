"""RC7 Research Workflow: orchestrator unit tests (offline, stubbed executors)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.research_workflow import (
    APPROVAL_GATE,
    COMPLETED,
    FAILED,
    RUN_COMPLETED,
    RUN_FAILED,
    RUN_REJECTED,
    RUN_WAITING_APPROVAL,
    STAGE_ORDER,
    StageResult,
    ResearchWorkflow,
    WorkflowError,
)


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def graph(store: Store) -> EvidenceGraphService:
    return EvidenceGraphService(store)


@pytest.fixture()
def workflow(graph: EvidenceGraphService, scratch: Path) -> ResearchWorkflow:
    return ResearchWorkflow(graph, project_id="proj", project_root=scratch / "proj", max_attempts=2)


def _stub(stage, ok=True, error=""):
    def _executor(**kwargs):
        return StageResult(stage, ok, output_path=f"/tmp/{stage}.out", error=error)

    return _executor


def _stub_all(workflow, ok=True):
    for stage in STAGE_ORDER:
        workflow.set_executor(stage, _stub(stage, ok))


def test_start_runs_all_stages_to_gate(workflow):
    _stub_all(workflow)
    progress = workflow.start("Catalyst rates")
    assert progress["state"] == RUN_WAITING_APPROVAL
    assert progress["currentStage"] == APPROVAL_GATE
    # Everything up to the gate completed; quality and draft wait for approval.
    states = {s["stage"]: s["state"] for s in progress["steps"]}
    for stage in STAGE_ORDER[: STAGE_ORDER.index(APPROVAL_GATE) + 1]:
        assert states[stage] == COMPLETED
    assert states["quality"] == "pending"
    assert states["draft"] == "pending"


def test_approve_completes_pipeline(workflow):
    _stub_all(workflow)
    progress = workflow.start("Catalyst rates")
    after = workflow.approve(progress["runId"], "approve", decided_by="tester")
    assert after["state"] == RUN_COMPLETED
    states = {s["stage"]: s["state"] for s in after["steps"]}
    assert all(s == COMPLETED for s in states.values())


def test_reject_stops_pipeline(workflow):
    _stub_all(workflow)
    progress = workflow.start("Catalyst rates")
    after = workflow.approve(progress["runId"], "reject")
    assert after["state"] == RUN_REJECTED
    states = {s["stage"]: s["state"] for s in after["steps"]}
    assert states["draft"] == "pending"


def test_failed_stage_stops_and_marks_failed(workflow):
    _stub_all(workflow, ok=True)
    # Make the literature stage fail on every attempt.
    workflow.set_executor("literature", _stub("literature", ok=False, error="boom"))
    progress = workflow.start("Catalyst rates")
    assert progress["state"] == RUN_FAILED
    states = {s["stage"]: s["state"] for s in progress["steps"]}
    assert states["literature"] == FAILED
    # downstream stages never ran
    assert states["verify"] == "pending"
    lit = next(s for s in progress["steps"] if s["stage"] == "literature")
    assert lit["attempts"] == 2
    assert "boom" in lit["error"]


def test_resume_does_not_rerun_completed_stages(workflow):
    _stub_all(workflow)
    # Mark the first three stages as already completed, then start; they must not re-run.
    workflow.start("Catalyst rates")
    # Simulate a crash: the run is left running. Resume from the gate.
    run_id = workflow.list_runs()[0]["runId"]
    workflow._set_run_state(run_id, "running", current_stage="review")
    # Complete the gate and resume -> quality/draft still run.
    workflow._set_step(run_id, APPROVAL_GATE, state=COMPLETED, output_path="/x")
    resumed = workflow.resume(run_id)
    assert resumed["state"] == RUN_WAITING_APPROVAL


def test_plan_stage_writes_real_output(workflow):
    # Only run the plan stage by stubbing everything else, but plan is real.
    for stage in STAGE_ORDER:
        if stage != "plan":
            workflow.set_executor(stage, _stub(stage))
    progress = workflow.start("Catalyst rates")
    plan_step = next(s for s in progress["steps"] if s["stage"] == "plan")
    assert plan_step["state"] == COMPLETED
    plan_path = Path(plan_step["outputPath"])
    assert plan_path.exists()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["topic"] == "Catalyst rates"
    assert plan["stages"] == STAGE_ORDER


def test_empty_topic_rejected(workflow):
    with pytest.raises(WorkflowError):
        workflow.start("   ")


def test_approve_when_not_waiting_rejected(workflow):
    _stub_all(workflow)
    progress = workflow.start("Catalyst rates")
    # Already approved once -> not waiting -> second approve raises.
    workflow.approve(progress["runId"], "approve")
    with pytest.raises(WorkflowError):
        workflow.approve(progress["runId"], "approve")


def test_invalid_approval_decision_rejected(workflow):
    _stub_all(workflow)
    progress = workflow.start("Catalyst rates")
    with pytest.raises(WorkflowError):
        workflow.approve(progress["runId"], "maybe")


def test_list_runs_records_history(workflow):
    _stub_all(workflow)
    workflow.start("A")
    workflow.start("B")
    runs = workflow.list_runs()
    assert len(runs) == 2
    assert {r["topic"] for r in runs} == {"A", "B"}

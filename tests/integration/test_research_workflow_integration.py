"""RC7 integration: end-to-end research workflow with real executors (real DB).

The literature/verify stages call the real Crossref client (a real external API); that test is
marked ``realnetwork`` and reported separately. The deterministic stages (plan, pdf, evidence,
methodology, claim_verify, review, quality, draft) run fully offline against a real SQLite
database.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.research_workflow import (
    APPROVAL_GATE,
    COMPLETED,
    RUN_COMPLETED,
    RUN_WAITING_APPROVAL,
    StageResult,
    ResearchWorkflow,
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
    return ResearchWorkflow(graph, project_id="proj", project_root=scratch / "proj", max_attempts=1)


def _make_pdf(path: Path) -> Path:
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    pages = [
        [("1 Introduction", 700, 12),
         ("The catalyst increases the reaction rate by 25 percent under standard conditions.", 680, 10),
         ("1", 200, 10)],
        [("2 Results", 700, 12),
         ("Drug A is associated with a 40 percent reduction in symptoms in this cohort.", 680, 10),
         ("2", 200, 10)],
    ]
    for page in pages:
        for text, y, size in page:
            cv.setFont("Helvetica", size)
            cv.drawString(72, y, text)
        cv.showPage()
    cv.save()
    path.write_bytes(buf.getvalue())
    return path


def _network_stub(stage: str):
    def _executor(**kwargs):
        return StageResult(stage, True, output_path=f"/tmp/{stage}.stub", detail={"stub": True})

    return _executor


# ------------------------------------------------------------------ deterministic chain
def test_deterministic_pipeline_real_executors(workflow, scratch):
    """Run the whole pipeline with real deterministic executors, stubbing only the two network
    stages (literature/verify), which are tested separately against real Crossref."""

    workflow.set_executor("literature", _network_stub("literature"))
    workflow.set_executor("verify", _network_stub("verify"))
    pdf = _make_pdf(scratch / "paper.pdf")
    progress = workflow.start("Catalyst reaction rates", pdf_path=pdf)
    assert progress["state"] == RUN_WAITING_APPROVAL
    assert progress["currentStage"] == APPROVAL_GATE

    after = workflow.approve(progress["runId"], "approve", decided_by="tester")
    assert after["state"] == RUN_COMPLETED
    states = {s["stage"]: s["state"] for s in after["steps"]}
    assert all(s == COMPLETED for s in states.values())


def test_real_pdf_stage_extracts_evidence_into_graph(workflow, scratch, graph):
    workflow.set_executor("literature", _network_stub("literature"))
    workflow.set_executor("verify", _network_stub("verify"))
    pdf = _make_pdf(scratch / "paper.pdf")
    workflow.start("Catalyst reaction rates", pdf_path=pdf)
    assert len(graph.list_evidence("proj")) > 0


def test_draft_stage_assembles_from_real_claims(workflow, scratch):
    workflow.set_executor("literature", _network_stub("literature"))
    workflow.set_executor("verify", _network_stub("verify"))
    claim = workflow.graph.create_claim(
        "proj", "The catalyst increases the reaction rate by 25 percent."
    )
    evidence = workflow.graph.create_evidence(
        "proj", "The catalyst increases the reaction rate by 25 percent."
    )
    workflow.graph.link_claim_evidence(
        "proj", claim["claim_id"], evidence["evidence_id"], "support"
    )
    pdf = _make_pdf(scratch / "paper.pdf")
    progress = workflow.start("Catalyst reaction rates", pdf_path=pdf)
    after = workflow.approve(progress["runId"], "approve")
    draft_step = next(s for s in after["steps"] if s["stage"] == "draft")
    draft = json.loads(Path(draft_step["outputPath"]).read_text(encoding="utf-8"))
    assert draft["sections"]
    assert "model" in draft["note"].lower()


# ------------------------------------------------------------------ real network stage
@pytest.mark.realnetwork
def test_real_literature_stage_hits_crossref(workflow):
    """The literature stage performs a real Crossref search; reported separately from offline."""

    from runtime.thesis.literature import Crossref

    try:
        Crossref(timeout=20).search("protein folding", limit=2)
    except Exception:  # noqa: BLE001 - network unavailable -> skip, do not fabricate
        pytest.skip("Crossref unreachable in this environment")
    progress = workflow.start("Protein folding mechanisms")
    lit = next(s for s in progress["steps"] if s["stage"] == "literature")
    assert lit["state"] in (COMPLETED, "failed")
    assert progress["state"] in (RUN_WAITING_APPROVAL, "failed")


# ------------------------------------------------------------------ schema + history
def test_schema_v17_and_integrity(store: Store):
    assert store.schema_version == SCHEMA_VERSION
    assert SCHEMA_VERSION >= 17
    tables = {
        r[0] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"workflow_runs", "workflow_steps", "workflow_approvals"} <= tables
    assert store.integrity() == ["ok"]


def test_approval_recorded_in_db(workflow):
    workflow.set_executor("literature", _network_stub("literature"))
    workflow.set_executor("verify", _network_stub("verify"))
    progress = workflow.start("Catalyst rates")
    workflow.approve(progress["runId"], "approve", decided_by="tester")
    rows = workflow.graph._conn().execute(
        "SELECT decision, decided_by, stage FROM workflow_approvals"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["decision"] == "approve"
    assert rows[0]["stage"] == APPROVAL_GATE

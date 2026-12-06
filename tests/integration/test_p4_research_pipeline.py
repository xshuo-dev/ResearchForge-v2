"""P4.4/P4.5: the research capability pipeline over real files, a real store and a real graph.

Drives evidence_extraction and claim_verification through the registry so the grounding, the
referential integrity and the recorded verdict are exercised exactly as the sidecar would run them.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.research.capabilities import Context, build_registry
from runtime.research.registry import CapabilityError
from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.project_manager import ResearchProjectService

QUOTE = "Transformer models use attention to connect the encoder and the decoder."


def _make_pdf(path: Path) -> Path:
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    cv.setFont("Helvetica", 12)
    cv.drawString(72, 720, "1 Introduction")
    cv.setFont("Helvetica", 10)
    cv.drawString(72, 700, QUOTE)
    cv.drawString(72, 680, "Multi-head attention lets the model attend to several subspaces at once.")
    cv.showPage()
    cv.save()
    path.write_bytes(buf.getvalue())
    return path


@pytest.fixture()
def store(scratch: Path) -> Store:
    store = Store(scratch / "db")
    store.migrate()
    try:
        yield store
    finally:
        store.close()


@pytest.fixture()
def project(store: Store, scratch: Path) -> str:
    return ResearchProjectService(store).create_project("pipe", str(scratch / "proj"))["project_id"]


@pytest.fixture()
def registry(store: Store, scratch: Path, project: str):
    graph = EvidenceGraphService(store)
    pdf = _make_pdf(scratch / "paper.pdf")
    return build_registry(Context(store=store, graph=graph)), graph, pdf, project


def _extract(reg, pdf, project) -> dict:
    return reg.execute(
        "evidence_extraction",
        projectId=project,
        filePath=str(pdf),
        pageNumber=1,
        text=QUOTE,
    )["evidence"]


def test_evidence_extraction_grounds_in_real_page_text(registry):
    reg, graph, pdf, project = registry
    evidence = _extract(reg, pdf, project)
    assert evidence["evidence_id"].startswith("evd_")
    assert evidence["quote"] == QUOTE
    stored = graph.get_evidence(project, evidence["evidence_id"])
    assert stored["quote"] == QUOTE
    assert len(graph._linked_sources(project, evidence["evidence_id"])) == 1
    locators = graph._linked_locators(project, evidence["evidence_id"])
    assert locators and locators[0]["page"] == 1


def test_evidence_extraction_refuses_text_not_on_the_page(registry):
    reg, _, pdf, project = registry
    with pytest.raises(CapabilityError):
        reg.execute(
            "evidence_extraction",
            projectId=project,
            filePath=str(pdf),
            pageNumber=1,
            text="a sentence that appears nowhere in this document",
        )


def test_evidence_extraction_is_idempotent_for_the_same_fragment(registry):
    reg, _, pdf, project = registry
    first = _extract(reg, pdf, project)
    second = reg.execute(
        "evidence_extraction", projectId=project, filePath=str(pdf), pageNumber=1, text=QUOTE
    )
    assert second["evidence"]["evidence_id"] == first["evidence_id"]
    assert second.get("reused") is True


def test_claim_verification_records_a_real_verdict(registry):
    reg, graph, pdf, project = registry
    evidence = _extract(reg, pdf, project)
    claim = graph.create_claim(
        project, "Transformer models use attention to connect the encoder and the decoder."
    )
    verdict = reg.execute(
        "claim_verification",
        projectId=project,
        claimId=claim["claim_id"],
        evidenceId=evidence["evidence_id"],
    )
    assert verdict["verdict"]["result"] in {
        "SUPPORTS", "PARTIALLY_SUPPORTS", "CONTRADICTS", "INSUFFICIENT"
    }
    records = graph.list_claim_verifications(project, claim_id=claim["claim_id"])
    assert records and records[-1]["result"] == verdict["verdict"]["result"]


def test_claim_verification_refuses_a_missing_claim(registry):
    reg, _, pdf, project = registry
    evidence = _extract(reg, pdf, project)
    with pytest.raises(CapabilityError):
        reg.execute(
            "claim_verification",
            projectId=project,
            claimId="clm_missing",
            evidenceId=evidence["evidence_id"],
        )


def test_extraction_then_verification_chain(registry):
    reg, graph, pdf, project = registry
    evidence = _extract(reg, pdf, project)
    claim = graph.create_claim(project, "Multi-head attention lets the model attend to several subspaces.")
    graph.link_claim_evidence(project, claim["claim_id"], evidence["evidence_id"], "support")
    verdict = reg.execute(
        "claim_verification",
        projectId=project,
        claimId=claim["claim_id"],
        evidenceId=evidence["evidence_id"],
    )
    assert verdict["evidenceId"] == evidence["evidence_id"]
    assert verdict["claimId"] == claim["claim_id"]

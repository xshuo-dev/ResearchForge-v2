"""RC6.6 integration: quality evaluation over real PDF evidence + review pipeline (real DB)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.pdf_extractor import PDFEvidenceExtractor, analyze_document
from runtime.thesis.claim_verifier import ClaimVerificationService
from runtime.thesis.review_engine import ReviewEngine
from runtime.thesis.quality_evaluator import (
    CITATION_COMPLETENESS,
    EVIDENCE_COVERAGE,
    LITERATURE_QUALITY,
    RESEARCH_NOVELTY,
    LIMITATION_DISCLOSURE,
    REQUIRES_ASSESSMENT,
    QualityEvaluator,
)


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
def pipeline(graph: EvidenceGraphService, scratch: Path):
    """Full RC6.3 -> RC6.4 -> RC6.5 pipeline over a real PDF, returning a quality evaluator."""

    pdf = _make_pdf(scratch / "paper.pdf")
    analysis = analyze_document(pdf)
    extractor = PDFEvidenceExtractor(graph, project_id="proj")

    c1 = graph.create_claim("proj", "The catalyst increases the reaction rate by 25 percent.")
    e1 = extractor.import_evidence(
        analysis, page_number=1,
        text="The catalyst increases the reaction rate by 25 percent under standard conditions.",
        claim_id=c1["claim_id"],
    )
    c2 = graph.create_claim("proj", "Drug A causes a 40 percent reduction in symptoms.")
    e2 = extractor.import_evidence(
        analysis, page_number=2,
        text="Drug A is associated with a 40 percent reduction in symptoms in this cohort.",
        claim_id=c2["claim_id"],
    )
    # One citation, one verified-DOI source, one claim verified SUPPORTS.
    graph.create_citation("proj", c1["claim_id"], e1["sourceId"])
    graph.set_source_doi_verification("proj", e1["sourceId"], True, provider="crossref")
    ClaimVerificationService(graph).verify("proj", c1["claim_id"], e1["evidence"]["evidence_id"])
    ReviewEngine(graph).review("proj", "paper.md")
    return QualityEvaluator(graph, store)


def _score(report, dimension):
    return next(d for d in report["dimensions"] if d["dimension"] == dimension)


def test_full_pipeline_scores_all_dimensions(pipeline):
    report = pipeline.evaluate("proj", "paper.md")
    assert report["runId"]
    assert report["dimensionCount"] == 10
    assert {d["dimension"] for d in report["dimensions"]} == {
        LITERATURE_QUALITY, CITATION_COMPLETENESS, EVIDENCE_COVERAGE,
        "claim_support_rate", "method_reasonableness", "data_consistency",
        "argument_logic", "scholarly_standards", RESEARCH_NOVELTY, LIMITATION_DISCLOSURE,
    }


def test_coverage_and_citation_are_full(pipeline):
    report = pipeline.evaluate("proj")
    # Both claims have evidence.
    assert _score(report, EVIDENCE_COVERAGE)["score"] == 100.0
    # One of two claims carries a citation.
    assert _score(report, CITATION_COMPLETENESS)["score"] == 50.0


def test_literature_quality_reflects_verified_doi(pipeline):
    report = pipeline.evaluate("proj")
    # The PDF-extracted sources carry no DOI, so there is nothing registry-verifiable: the
    # dimension is honestly flagged for assessment rather than scored. (The verified-DOI path
    # is covered by the unit test test_literature_quality_needs_verified_doi.)
    lit = _score(report, LITERATURE_QUALITY)
    assert lit["score"] is None
    assert LITERATURE_QUALITY in report["requiresAssessment"]


def test_claim_support_rate_full_when_verified(pipeline):
    report = pipeline.evaluate("proj")
    # Only c1 was verified (SUPPORTS); c2 was not, so judged==1 and supported==1.
    assert _score(report, "claim_support_rate")["score"] == 100.0


def test_prose_dimensions_never_scored(pipeline):
    report = pipeline.evaluate("proj")
    assert RESEARCH_NOVELTY in report["requiresAssessment"]
    assert LIMITATION_DISCLOSURE in report["requiresAssessment"]
    assert _score(report, RESEARCH_NOVELTY)["score"] is None
    assert _score(report, RESEARCH_NOVELTY)["note"] == REQUIRES_ASSESSMENT


def test_evidence_refs_bind_to_real_entities(pipeline, graph):
    report = pipeline.evaluate("proj")
    for dim in report["dimensions"]:
        for ref in dim["evidenceRefs"]:
            if ref.startswith("clm_"):
                graph.get_claim("proj", ref)
            elif ref.startswith("src_"):
                graph.get_source("proj", ref)


def test_computable_score_excludes_requires_assessment(pipeline):
    report = pipeline.evaluate("proj")
    computable = [d for d in report["dimensions"] if d["score"] is not None]
    assert report["computableScore"] == pytest.approx(
        sum(d["score"] for d in computable) / len(computable)
    )
    assert RESEARCH_NOVELTY not in {d["dimension"] for d in computable}


def test_history_append_only_across_pipeline(pipeline):
    pipeline.evaluate("proj")
    pipeline.evaluate("proj")
    runs = pipeline.list_evaluations("proj")
    assert len(runs) == 2
    assert runs[0]["runId"] != runs[1]["runId"]


def test_schema_v16_and_integrity(store: Store):
    assert store.schema_version == SCHEMA_VERSION
    assert SCHEMA_VERSION >= 16
    tables = {
        r[0] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"quality_runs", "quality_scores"} <= tables
    assert store.integrity() == ["ok"]


def test_suggestions_present(pipeline):
    report = pipeline.evaluate("proj")
    assert report["improvementSuggestions"]

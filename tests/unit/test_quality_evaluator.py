"""RC6.6 Quality Evaluation: engine unit tests (offline, deterministic rules)."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.quality_evaluator import (
    CLAIM_SUPPORT_RATE,
    CITATION_COMPLETENESS,
    DATA_CONSISTENCY,
    EVIDENCE_COVERAGE,
    LITERATURE_QUALITY,
    LIMITATION_DISCLOSURE,
    METHOD_REASONABLENESS,
    RESEARCH_NOVELTY,
    REQUIRES_ASSESSMENT,
    SCHOLARLY_STANDARDS,
    ARGUMENT_LOGIC,
    QualityEvaluationError,
    QualityEvaluator,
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
def evaluator(graph: EvidenceGraphService) -> QualityEvaluator:
    return QualityEvaluator(graph)


def _score(report, dimension):
    return next(d for d in report["dimensions"] if d["dimension"] == dimension)


def _seed_basic(graph, project_id="proj"):
    claim = graph.create_claim(project_id, "The catalyst increases the reaction rate by 25 percent.")
    source = graph.create_source(project_id, "pdf", title="P", doi="10.9/x")
    evidence = graph.create_evidence(project_id, "The catalyst increases the reaction rate by 25 percent.")
    graph.link_evidence_source(project_id, evidence["evidence_id"], source["source_id"])
    graph.link_claim_evidence(project_id, claim["claim_id"], evidence["evidence_id"], "support")
    return claim, source, evidence


def test_empty_project_marks_dimensions_requires_assessment(evaluator, graph):
    report = evaluator.evaluate("proj")
    # No claims / no sources: the computable dimensions cannot be scored and are flagged.
    assert _score(report, EVIDENCE_COVERAGE)["score"] is None
    assert _score(report, LITERATURE_QUALITY)["score"] is None
    # The prose-dependent dimensions are always requires-assessment.
    assert _score(report, RESEARCH_NOVELTY)["score"] is None
    assert RESEARCH_NOVELTY in report["requiresAssessment"]
    assert LIMITATION_DISCLOSURE in report["requiresAssessment"]


def test_computable_dimensions_score_with_basis(evaluator, graph):
    _seed_basic(graph)
    report = evaluator.evaluate("proj")
    coverage = _score(report, EVIDENCE_COVERAGE)
    assert coverage["score"] == 100.0
    assert coverage["basis"]
    assert coverage["evidenceRefs"]  # bound to a real claim id


def test_literature_quality_needs_verified_doi(evaluator, graph):
    claim, source, evidence = _seed_basic(graph)
    # DOI is unverified by default -> literature quality is 0.
    report = evaluator.evaluate("proj")
    lit = _score(report, LITERATURE_QUALITY)
    assert lit["score"] == 0.0
    # Upgrade the DOI -> literature quality rises to 100.
    graph.set_source_doi_verification("proj", source["source_id"], True, provider="crossref")
    report2 = evaluator.evaluate("proj")
    assert _score(report2, LITERATURE_QUALITY)["score"] == 100.0


def test_citation_completeness(evaluator, graph):
    claim, source, evidence = _seed_basic(graph)
    assert _score(evaluator.evaluate("proj"), CITATION_COMPLETENESS)["score"] == 0.0
    graph.create_citation("proj", claim["claim_id"], source["source_id"])
    report = evaluator.evaluate("proj")
    assert _score(report, CITATION_COMPLETENESS)["score"] == 100.0


def test_claim_support_rate_requires_verification(evaluator, graph):
    claim, source, evidence = _seed_basic(graph)
    # No RC6.4 verdict recorded -> support rate is unknown.
    assert _score(evaluator.evaluate("proj"), CLAIM_SUPPORT_RATE)["score"] is None
    graph.record_claim_verification(
        "proj", claim["claim_id"], evidence["evidence_id"], "SUPPORTS", "covers all assertions"
    )
    report = evaluator.evaluate("proj")
    assert _score(report, CLAIM_SUPPORT_RATE)["score"] == 100.0


def test_method_and_data_consistency_deduct_from_review_findings(evaluator, graph):
    claim, source, evidence = _seed_basic(graph)
    # Insert review findings directly (as the review engine would).
    graph._conn().execute(
        "INSERT INTO review_runs (run_id, project_id, state, created_at) VALUES (?,?,?,?)",
        ("rvw_t", "proj", "completed", "2026-01-01T00:00:00+08:00"),
    )
    conn = graph._conn()
    conn.execute(
        "INSERT INTO review_findings"
        " (finding_id, run_id, project_id, reviewer, category, severity, message,"
        "  claim_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        ("fnd_m", "rvw_t", "proj", "methodology-reviewer", "assertion_not_established",
         "major", "m", claim["claim_id"], "2026-01-01T00:00:00+08:00"),
    )
    conn.execute(
        "INSERT INTO review_findings"
        " (finding_id, run_id, project_id, reviewer, category, severity, message,"
        "  claim_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        ("fnd_d", "rvw_t", "proj", "data-reviewer", "numeric_inconsistency",
         "critical", "d", claim["claim_id"], "2026-01-01T00:00:00+08:00"),
    )
    conn.commit()
    report = evaluator.evaluate("proj")
    assert _score(report, METHOD_REASONABLENESS)["score"] == 80.0
    assert _score(report, DATA_CONSISTENCY)["score"] == 70.0


def test_argument_logic_and_scholarly_standards(evaluator, graph):
    claim, source, evidence = _seed_basic(graph)
    graph.create_citation("proj", claim["claim_id"], source["source_id"])
    graph.record_claim_verification(
        "proj", claim["claim_id"], evidence["evidence_id"], "SUPPORTS", "ok"
    )
    report = evaluator.evaluate("proj")
    assert _score(report, ARGUMENT_LOGIC)["score"] == 100.0
    # Scholarly standards = avg(citation=100, literature=0 because DOI unverified) = 50.
    assert _score(report, SCHOLARLY_STANDARDS)["score"] == 50.0


def test_overall_is_computable_aggregate_only(evaluator, graph):
    _seed_basic(graph)
    report = evaluator.evaluate("proj")
    computable = [d for d in report["dimensions"] if d["score"] is not None]
    expected = sum(d["score"] for d in computable) / len(computable)
    assert report["computableScore"] == pytest.approx(expected)
    # The requires-assessment dimensions are never folded into the aggregate.
    assert set(report["requiresAssessment"]) & {RESEARCH_NOVELTY, LIMITATION_DISCLOSURE}


def test_history_append_only(evaluator, graph):
    _seed_basic(graph)
    evaluator.evaluate("proj")
    evaluator.evaluate("proj")
    assert len(evaluator.list_evaluations("proj")) == 2


def test_get_evaluation_unknown_run_raises(evaluator):
    with pytest.raises(QualityEvaluationError):
        evaluator.get_evaluation("proj", "qlt_nope")


def test_suggestions_flag_low_and_requires_assessment(evaluator, graph):
    report = evaluator.evaluate("proj")
    suggestions = report["improvementSuggestions"]
    assert any("requires human assessment" in s for s in suggestions)

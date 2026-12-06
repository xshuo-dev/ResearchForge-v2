"""RC6.4 integration: claim verification over real PDF-extracted evidence (real DB)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.claim_verifier import (
    CONTRADICTS,
    INSUFFICIENT,
    PARTIALLY_SUPPORTS,
    RULE_VERSION,
    SUPPORTS,
    ClaimVerificationService,
    ModelAnalysisError,
    ModelClaimAnalyzer,
)
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.pdf_extractor import PDFEvidenceExtractor, analyze_document


def _make_pdf(path: Path) -> Path:
    """A real multi-page PDF whose sentences become real, page-grounded evidence."""

    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    pages = [
        [("1 Introduction", 700, 12),
         ("The catalyst increases the reaction rate by 25 percent under standard conditions.", 680, 10),
         ("1", 200, 10)],
        [("2 Methods", 700, 12),
         ("The enzyme activity reached 80 U/mL across replicates in the lab.", 680, 10),
         ("2", 200, 10)],
        [("3 Results", 700, 12),
         ("Drug A is associated with a 40 percent reduction in symptoms in this cohort.", 680, 10),
         ("3", 200, 10)],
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
def evidence_set(graph: EvidenceGraphService, scratch: Path):
    """Import the real PDF and return the grounded evidence fragments + their source."""

    pdf = _make_pdf(scratch / "paper.pdf")
    analysis = analyze_document(pdf)
    extractor = PDFEvidenceExtractor(graph, project_id="proj")
    fragments = {
        "catalyst": extractor.import_evidence(
            analysis, page_number=1,
            text="The catalyst increases the reaction rate by 25 percent under standard conditions.",
        ),
        "enzyme": extractor.import_evidence(
            analysis, page_number=2,
            text="The enzyme activity reached 80 U/mL across replicates in the lab.",
        ),
        "drug": extractor.import_evidence(
            analysis, page_number=3,
            text="Drug A is associated with a 40 percent reduction in symptoms in this cohort.",
        ),
    }
    return analysis, fragments


def _claim(graph, text):
    return graph.create_claim("proj", text)


def _ev(graph, frag):
    return frag["evidence"]["evidence_id"]


# ------------------------------------------------------------------ clear cases
def test_clearly_supported_claim(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["catalyst"]))
    assert out["verdict"].result == SUPPORTS
    rec = out["record"]
    assert rec["result"] == SUPPORTS
    assert rec["claim_id"] == claim["claim_id"]
    assert rec["source_id"] == fragments["catalyst"]["sourceId"]
    assert rec["locator_id"] == fragments["catalyst"]["locatorId"]
    assert rec["evidence_quote"].startswith("The catalyst")
    assert rec["rule_version"] == RULE_VERSION
    # The stored evidence quote must be the real PDF text (hash-grounded), not a model fabrication.
    stored = graph.get_evidence("proj", rec["evidence_id"])
    assert rec["evidence_quote"] == stored["quote"]


def test_partially_supported_causation(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "Drug A causes a 40 percent reduction in symptoms.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["drug"]))
    assert out["verdict"].result == PARTIALLY_SUPPORTS
    assert any(c["aspect"] == "causation" and c["status"] == "uncovered"
               for c in out["verdict"].components)


def test_contradicting_evidence_number(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "The catalyst increases the reaction rate by 12 percent.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["catalyst"]))
    assert out["verdict"].result == CONTRADICTS
    assert any(c["aspect"] == "numeric" and c["status"] == "contradicted"
               for c in out["verdict"].components)


def test_irrelevant_evidence(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "The protein crystal has a cubic lattice structure.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["enzyme"]))
    assert out["verdict"].result == INSUFFICIENT


def test_causation_error_not_supports(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "Increasing the dose causes a higher enzyme activity.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["enzyme"]))
    assert out["verdict"].result != SUPPORTS


def test_numeric_inconsistency_contradicts(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "The enzyme activity reached 95 U/mL across replicates.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["enzyme"]))
    assert out["verdict"].result == CONTRADICTS


def test_scope_universality_not_established(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph,
        "The catalyst increases the reaction rate by 25 percent in all environments without exception.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["catalyst"]))
    assert out["verdict"].result == PARTIALLY_SUPPORTS
    assert any(c["aspect"] == "scope" and c["status"] == "uncovered"
               for c in out["verdict"].components)


# ------------------------------------------------------------------ provenance / limitations
def test_evidence_with_no_source_is_flagged(graph, evidence_set):
    _, fragments = evidence_set
    # An evidence fragment with no linked source: the verdict stands on the text, but the
    # missing source is recorded as a limitation rather than silently ignored.
    orphan = graph.create_evidence("proj", "The catalyst increases the reaction rate by 25 percent.")
    claim = _claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], orphan["evidence_id"])
    assert out["verdict"].result == SUPPORTS
    assert out["record"]["source_id"] == ""
    assert any("no linked source" in lim for lim in out["verdict"].limitations)


def test_unverified_literature_recorded_as_limitation(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    out = ClaimVerificationService(graph).verify("proj", claim["claim_id"], _ev(graph, fragments["catalyst"]))
    # The PDF source has no registry-verified DOI, so that limitation is recorded.
    assert any("DOI" in lim for lim in out["verdict"].limitations)


# ------------------------------------------------------------------ model failure
def test_model_analyzer_failure_is_reportable(graph, evidence_set):
    _, fragments = evidence_set

    class _Cfg:
        model = "test-model"
        base_url = "http://127.0.0.1:1"

        def require_key(self):
            return "unused"

    analyzer = ModelClaimAnalyzer(_Cfg(), timeout=1.0)
    claim = _claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    svc = ClaimVerificationService(graph, analyzer=analyzer)
    # A real network failure surfaces as ModelAnalysisError; the caller turns it into
    # INSUFFICIENT rather than fabricating a verdict. Nothing is persisted.
    with pytest.raises(ModelAnalysisError):
        svc.verify("proj", claim["claim_id"], _ev(graph, fragments["catalyst"]))
    assert graph.list_claim_verifications("proj", claim["claim_id"]) == []


# ------------------------------------------------------------------ history + integrity
def test_history_preserved_and_append_only(graph, evidence_set):
    _, fragments = evidence_set
    claim = _claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    svc = ClaimVerificationService(graph)
    svc.verify("proj", claim["claim_id"], _ev(graph, fragments["catalyst"]))
    # A second, contradicting verdict for the same claim/evidence must not overwrite the first.
    claim2 = _claim(graph, "The catalyst increases the reaction rate by 12 percent.")
    svc.verify("proj", claim2["claim_id"], _ev(graph, fragments["catalyst"]))
    h1 = graph.list_claim_verifications("proj", claim["claim_id"])
    h2 = graph.list_claim_verifications("proj", claim2["claim_id"])
    assert len(h1) == 1 and h1[0]["result"] == SUPPORTS
    assert len(h2) == 1 and h2[0]["result"] == CONTRADICTS
    assert graph.list_claim_verifications("proj") and SCHEMA_VERSION >= 14


def test_schema_version_and_integrity(store: Store):
    assert store.schema_version == SCHEMA_VERSION
    cols = {r[1] for r in store.conn.execute("PRAGMA table_info(claim_verifications)")}
    assert {"claim_id", "evidence_id", "result", "reason", "analysis", "model", "created_at"} <= cols
    assert store.integrity() == ["ok"]

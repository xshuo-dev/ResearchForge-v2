"""RC6.5 integration: multi-agent review over real PDF-extracted evidence (real DB)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.pdf_extractor import PDFEvidenceExtractor, analyze_document
from runtime.thesis.review_engine import (
    CRITICAL,
    DATA_REVIEWER,
    EVIDENCE_REVIEWER,
    LITERATURE_REVIEWER,
    METHODOLOGY_REVIEWER,
    REVIEWER_ROLES,
    ReviewEngine,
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
        [("3 Methods", 700, 12),
         ("The enzyme activity reached 80 U/mL across replicates in the lab.", 680, 10),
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
def paper(graph: EvidenceGraphService, scratch: Path):
    """Import a real multi-page PDF and create claims linked to its grounded evidence."""

    pdf = _make_pdf(scratch / "paper.pdf")
    analysis = analyze_document(pdf)
    extractor = PDFEvidenceExtractor(graph, project_id="proj")

    catalyst = graph.create_claim("proj", "The catalyst increases the reaction rate by 25 percent.")
    extractor.import_evidence(
        analysis, page_number=1,
        text="The catalyst increases the reaction rate by 25 percent under standard conditions.",
        claim_id=catalyst["claim_id"],
    )
    drug = graph.create_claim("proj", "Drug A causes a 40 percent reduction in symptoms.")
    extractor.import_evidence(
        analysis, page_number=2,
        text="Drug A is associated with a 40 percent reduction in symptoms in this cohort.",
        claim_id=drug["claim_id"],
    )
    enzyme = graph.create_claim("proj", "The enzyme activity reached 80 U/mL across replicates.")
    extractor.import_evidence(
        analysis, page_number=3,
        text="The enzyme activity reached 80 U/mL across replicates in the lab.",
        claim_id=enzyme["claim_id"],
    )
    # A claim with no evidence at all, that makes a strong assertion.
    graph.create_claim("proj", "All systems always scale linearly without any exception.")
    return analysis


def _engine(graph) -> ReviewEngine:
    return ReviewEngine(graph)


# ------------------------------------------------------------------ run + persistence
def test_review_run_persists_with_all_four_reviewers(graph, paper):
    report = _engine(graph).review("proj", "paper.md")
    assert report["state"] == "completed"
    assert report["reviewerCount"] == len(REVIEWER_ROLES)
    reviewers_in_findings = {f["reviewer"] for f in report["findings"]}
    # The clean fixture has an unverified source, an orphan claim and a causal claim, so these
    # three reviewers have findings. The data reviewer runs (reviewerCount == 4) but legitimately
    # has nothing to flag when no claim contradicts its evidence numerically.
    assert {LITERATURE_REVIEWER, EVIDENCE_REVIEWER, METHODOLOGY_REVIEWER} <= reviewers_in_findings


def test_findings_carry_real_evidence_refs(graph, paper):
    report = _engine(graph).review("proj")
    for finding in report["findings"]:
        if finding["claim_id"]:
            # The referenced claim and evidence must be real graph entities.
            graph.get_claim("proj", finding["claim_id"])
            if finding["evidence_id"]:
                stored = graph.get_evidence("proj", finding["evidence_id"])
                assert finding["evidence_ref"] == stored["quote"][:200]


def test_literature_reviewer_flags_unverified_pdf_source(graph, paper):
    report = _engine(graph).review("proj")
    lit = [f for f in report["findings"] if f["reviewer"] == LITERATURE_REVIEWER
           and f["category"] == "source_unverified"]
    assert lit
    assert all(f["source_id"].startswith("src_") for f in lit)


def test_methodology_reviewer_flags_causal_assertion(graph, paper):
    report = _engine(graph).review("proj")
    meth = [f for f in report["findings"] if f["reviewer"] == METHODOLOGY_REVIEWER
            and f["category"] == "assertion_not_established"]
    assert meth
    assert any(f["severity"] == CRITICAL or f["severity"] in ("major", "critical") for f in meth)


def test_evidence_reviewer_flags_orphan_claim(graph, paper):
    report = _engine(graph).review("proj")
    missing = [f for f in report["findings"] if f["category"] == "evidence_missing"]
    assert missing
    # The orphan claim makes a universal/strong assertion, so it is critical.
    assert any(f["severity"] == CRITICAL for f in missing)


def test_data_reviewer_flags_numeric_contradiction(graph, paper):
    claim = graph.create_claim("proj", "The catalyst increases the reaction rate by 99 percent.")
    catalyst_evidence = next(
        e for e in graph.list_evidence("proj") if "25 percent" in e["quote"]
    )
    graph.link_claim_evidence("proj", claim["claim_id"], catalyst_evidence["evidence_id"], "support")
    report = _engine(graph).review("proj")
    data = [f for f in report["findings"] if f["reviewer"] == DATA_REVIEWER]
    assert data
    assert any(f["category"] == "numeric_inconsistency" and f["severity"] == CRITICAL for f in data)


# ------------------------------------------------------------------ conflicts
def test_conflict_detection_does_not_vote(graph, paper):
    """A claim where the evidence is unsupported while another reviewer has a finding is
    recorded as a conflict for human adjudication, not resolved by majority."""

    # The orphan strong claim triggers an evidence_missing finding; if any other reviewer also
    # reported on the same claim, a conflict is recorded. Build a deliberate conflict: add a
    # data finding target by making a claim whose numbers contradict its evidence.
    claim = graph.create_claim("proj", "The catalyst increases the reaction rate by 99 percent.")
    catalyst_evidence = None
    for e in graph.list_evidence("proj"):
        if "25 percent" in e["quote"]:
            catalyst_evidence = e
            break
    # Link the existing 25-percent catalyst evidence to the 99-percent claim to force a numeric
    # contradiction (data reviewer) alongside the evidence reviewer's findings on the claim.
    graph.link_claim_evidence("proj", claim["claim_id"], catalyst_evidence["evidence_id"], "support")
    report2 = _engine(graph).review("proj")
    conflicts = report2["conflicts"]
    # The 99-vs-25 numeric contradiction creates a data finding; the evidence reviewer on the
    # same claim also reports, so a conflict is recorded (not adjudicated by vote).
    claim_conflicts = [c for c in conflicts if c["claim_id"] == claim["claim_id"]]
    assert claim_conflicts
    assert claim_conflicts[0]["state"] == "open"
    assert len(claim_conflicts[0]["reviewers"]) >= 2


# ------------------------------------------------------------------ history + integrity
def test_history_is_append_only(graph, paper):
    engine = _engine(graph)
    engine.review("proj", "v1")
    engine.review("proj", "v1")
    runs = engine.list_reviews("proj")
    assert len(runs) == 2
    assert runs[0]["runId"] != runs[1]["runId"]


def test_schema_v15_and_integrity(store: Store):
    assert store.schema_version == SCHEMA_VERSION
    assert SCHEMA_VERSION >= 15
    tables = {
        r[0]
        for r in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {"review_runs", "review_findings", "review_conflicts"} <= tables
    assert store.integrity() == ["ok"]


def test_conflict_reviewers_json_roundtrip(graph, paper):
    report = _engine(graph).review("proj")
    for conflict in report["conflicts"]:
        assert isinstance(conflict["reviewers"], list)
        assert conflict["description"]

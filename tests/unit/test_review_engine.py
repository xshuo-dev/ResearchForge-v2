"""RC6.5 Multi-Agent Review: engine unit tests (offline, deterministic)."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.review_engine import (
    CRITICAL,
    EVIDENCE_REVIEWER,
    INFO,
    LITERATURE_REVIEWER,
    MAJOR,
    METHODOLOGY_REVIEWER,
    MINOR,
    REVIEWER_ROLES,
    ReviewError,
    ReviewEngine,
    ReviewFinding,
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
def engine(graph: EvidenceGraphService) -> ReviewEngine:
    return ReviewEngine(graph, store=None)


def _seed(graph, project_id="proj"):
    """A claim with linked evidence + locator + source, and one orphan claim."""

    claim = graph.create_claim(project_id, "The catalyst increases the reaction rate by 25 percent.")
    source = graph.create_source(project_id, "pdf", title="Paper", doi="10.9/x")
    evidence = graph.create_evidence(project_id, "The catalyst increases the reaction rate by 25 percent.")
    locator = graph.create_locator(project_id, source["source_id"], "page", page=4)
    graph.link_evidence_source(project_id, evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator(project_id, evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence(project_id, claim["claim_id"], evidence["evidence_id"], "support")
    # An unsupported, strongly-asserted claim.
    orphan = graph.create_claim(project_id, "All systems always scale linearly without exception.")
    return claim, evidence, source, orphan


def test_severity_validation_rejects_unknown():
    with pytest.raises(ReviewError):
        ReviewFinding(reviewer=EVIDENCE_REVIEWER, category="x", severity="bogus", message="m")


def test_review_persists_run_and_findings(engine, graph):
    _seed(graph)
    report = engine.review("proj", "paper.md")
    assert report["state"] == "completed"
    assert report["reviewerCount"] == len(REVIEWER_ROLES)
    assert report["findingCount"] == len(report["findings"])
    # The orphan, strongly-asserted claim is flagged as missing evidence (critical).
    missing = [f for f in report["findings"] if f["category"] == "evidence_missing"]
    assert missing and any(f["severity"] == CRITICAL for f in missing)


def test_findings_reference_real_entities(engine, graph):
    claim, evidence, source, _ = _seed(graph)
    report = engine.review("proj")
    # The literature reviewer flags the unverified DOI source; it must reference real ids.
    lit = [f for f in report["findings"] if f["reviewer"] == LITERATURE_REVIEWER]
    assert lit
    assert any(f["source_id"] == source["source_id"] for f in lit)
    assert lit[0]["evidence_id"] == evidence["evidence_id"]


def test_evidence_reviewer_flags_locator_and_doi(engine, graph):
    # An evidence with a source that has an unverified DOI is flagged.
    claim = graph.create_claim("proj", "The enzyme reached 80 U/mL in the sample.")
    source = graph.create_source("proj", "pdf", title="P", doi="10.9/y")
    evidence = graph.create_evidence("proj", "The enzyme reached 80 U/mL in the sample.")
    graph.link_evidence_source("proj", evidence["evidence_id"], source["source_id"])
    graph.link_claim_evidence("proj", claim["claim_id"], evidence["evidence_id"], "support")
    report = engine.review("proj")
    ev = [f for f in report["findings"] if f["reviewer"] == EVIDENCE_REVIEWER]
    assert any(f["category"] == "source_unverified" for f in ev)


def test_methodology_reviewer_flags_causal_claim(engine, graph):
    claim = graph.create_claim("proj", "Drug A causes a 40 percent reduction in symptoms.")
    source = graph.create_source("proj", "pdf", title="P")
    evidence = graph.create_evidence("proj", "Drug A is associated with a 40 percent reduction in symptoms.")
    locator = graph.create_locator("proj", source["source_id"], "page", page=2)
    graph.link_evidence_source("proj", evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator("proj", evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence("proj", claim["claim_id"], evidence["evidence_id"], "support")
    report = engine.review("proj")
    meth = [f for f in report["findings"] if f["reviewer"] == METHODOLOGY_REVIEWER]
    assert any(f["category"] == "assertion_not_established" and f["severity"] == MAJOR for f in meth)


def test_parallel_and_serial_match(engine, graph):
    _seed(graph)
    par = engine.review("proj", "p.md", parallel=True)
    ser = engine.review("proj", "p.md", parallel=False)
    # The set of (reviewer, category) findings is identical regardless of execution order.
    key = lambda r: sorted((f["reviewer"], f["category"]) for f in r["findings"])
    assert key(par) == key(ser)


def test_history_append_only(engine, graph):
    _seed(graph)
    engine.review("proj")
    engine.review("proj")
    runs = engine.list_reviews("proj")
    assert len(runs) == 2
    assert runs[0]["runId"] != runs[1]["runId"]


def test_get_review_unknown_run_raises(engine):
    with pytest.raises(ReviewError):
        engine.get_review("proj", "rvw_nope")


def test_dimensions_aggregate_worst_severity(engine, graph):
    _seed(graph)
    report = engine.review("proj")
    assert "evidence-reviewer" in report["dimensions"]
    assert report["dimensions"]["evidence-reviewer"] == "critical"


def test_no_claims_flagged_by_literature_reviewer(engine, graph):
    report = engine.review("proj")
    lit = [f for f in report["findings"] if f["reviewer"] == LITERATURE_REVIEWER]
    assert any(f["category"] == "no_claims" and f["severity"] == MAJOR for f in lit)

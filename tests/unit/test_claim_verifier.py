"""RC6.4 Claim Verification Engine: analyzer + service unit tests (rule-based, offline)."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.claim_verifier import (
    CONTRADICTS,
    INSUFFICIENT,
    PARTIALLY_SUPPORTS,
    RULE_VERSION,
    SUPPORTS,
    ClaimVerificationService,
    ClaimVerificationError,
    ModelAnalysisError,
    analyze_claim_evidence,
)
from runtime.thesis.evidence_graph import (
    EvidenceGraphError,
    EvidenceGraphService,
    NotFoundError,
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
def service(graph: EvidenceGraphService) -> ClaimVerificationService:
    return ClaimVerificationService(graph)


def _verdict(claim: str, evidence: str, **kw):
    return analyze_claim_evidence(claim, evidence, **kw)


# ------------------------------------------------------------------ P5 analyzer cases
def test_clearly_supported_claim():
    v = _verdict(
        "The catalyst increases the reaction rate by 25 percent.",
        "The catalyst increases the reaction rate by 25 percent under standard conditions.",
    )
    assert v.result == SUPPORTS
    assert v.evidence_quote
    assert v.source == "rule"


def test_partially_supported_claim_causation_vs_correlation():
    v = _verdict(
        "Drug A causes a 40 percent reduction in symptoms.",
        "Drug A is associated with a 40 percent reduction in symptoms in this cohort.",
    )
    assert v.result == PARTIALLY_SUPPORTS
    assert any(c["aspect"] == "causation" and c["status"] == "uncovered" for c in v.components)


def test_contradicting_evidence_number():
    v = _verdict(
        "The catalyst increases the reaction rate by 25 percent.",
        "The catalyst increases the reaction rate by 12 percent in our measurements.",
    )
    assert v.result == CONTRADICTS
    assert any(c["aspect"] == "numeric" and c["status"] == "contradicted" for c in v.components)


def test_irrelevant_evidence_is_insufficient():
    v = _verdict(
        "The protein is 42 kDa in size.",
        "The market price of steel rose sharply last quarter across the region.",
    )
    assert v.result == INSUFFICIENT


def test_causation_error_is_not_supports():
    v = _verdict(
        "Increasing temperature causes the yield to rise.",
        "Increasing temperature is correlated with a higher yield.",
    )
    assert v.result == PARTIALLY_SUPPORTS
    assert v.result != SUPPORTS


def test_numeric_inconsistency_contradicts():
    v = _verdict(
        "The mean score reached 88 points.",
        "The mean score reached 71 points across the sample.",
    )
    assert v.result == CONTRADICTS


def test_scope_universality_not_established():
    v = _verdict(
        "All patients recovered completely after treatment.",
        "Some patients recovered after treatment.",
    )
    assert v.result == PARTIALLY_SUPPORTS
    assert any(c["aspect"] == "scope" and c["status"] == "uncovered" for c in v.components)


def test_direction_of_effect_contradiction():
    v = _verdict(
        "Drug A increases symptom severity over time.",
        "Drug A decreases symptom severity over time.",
    )
    assert v.result == CONTRADICTS


def test_empty_claim_is_insufficient():
    v = _verdict("", "some evidence text that does not matter")
    assert v.result == INSUFFICIENT


def test_empty_evidence_is_insufficient():
    v = _verdict("The system achieves high throughput.", "")
    assert v.result == INSUFFICIENT


def test_keyword_overlap_does_not_force_supports():
    # Same topic words, but the evidence does not establish the claim's actual assertion
    # (a number the evidence never states). Must not be a blanket SUPPORTS.
    v = _verdict(
        "The catalyst increases the reaction rate to 99 percent.",
        "The catalyst and the reaction rate were studied carefully in the lab.",
    )
    assert v.result != SUPPORTS
    assert v.result in (PARTIALLY_SUPPORTS, INSUFFICIENT)


def test_limitations_recorded_for_unverified_source():
    source = {"source_id": "src_x", "doi_verification": "unverified"}
    v = _verdict(
        "The enzyme activity rose to 80 U/mL.",
        "The enzyme activity increased to 80 U/mL across replicates.",
        source=source,
    )
    assert any("DOI" in lim for lim in v.limitations)


# ------------------------------------------------------------------ service / persistence
def _chain(graph, project_id="proj"):
    claim = graph.create_claim(project_id, "The method reduces latency by 30 percent in the benchmark.")
    source = graph.create_source(project_id, "pdf", title="Paper", doi="10.1/x")
    evidence = graph.create_evidence(
        project_id, "The method reduces latency by 30 percent in the benchmark."
    )
    locator = graph.create_locator(project_id, source["source_id"], "page", page=7)
    graph.link_evidence_source(project_id, evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator(project_id, evidence["evidence_id"], locator["locator_id"])
    return claim, evidence, source, locator


def test_service_records_verdict(service, graph):
    claim, evidence, source, locator = _chain(graph)
    out = service.verify("proj", claim["claim_id"], evidence["evidence_id"])
    assert out["verdict"].result == SUPPORTS
    rec = out["record"]
    assert rec["result"] == SUPPORTS
    assert rec["claim_id"] == claim["claim_id"]
    assert rec["evidence_id"] == evidence["evidence_id"]
    assert rec["source_id"] == source["source_id"]
    assert rec["locator_id"] == locator["locator_id"]
    assert rec["rule_version"] == RULE_VERSION
    assert rec["evidence_quote"]
    assert rec["analysis"]["source"] == "rule"


def test_verdict_unknown_claim_raises(service, graph):
    claim, evidence, _, _ = _chain(graph)
    with pytest.raises(NotFoundError):
        service.verify("proj", "clm_missing", evidence["evidence_id"])


def test_verdict_unknown_evidence_raises(service, graph):
    claim, _, _, _ = _chain(graph)
    with pytest.raises(NotFoundError):
        service.verify("proj", claim["claim_id"], "evd_missing")


def test_verdict_invalid_result_rejected(graph):
    claim, evidence, _, _ = _chain(graph)
    with pytest.raises(EvidenceGraphError):
        graph.record_claim_verification("proj", claim["claim_id"], evidence["evidence_id"],
                                       "MAYBE", "reason")


def test_history_appended_not_overwritten(service, graph):
    claim, evidence, _, _ = _chain(graph)
    service.verify("proj", claim["claim_id"], evidence["evidence_id"])
    service.verify("proj", claim["claim_id"], evidence["evidence_id"])
    history = graph.list_claim_verifications("proj", claim["claim_id"])
    assert len(history) == 2
    assert history[0]["verification_id"] != history[1]["verification_id"]


def test_record_with_no_record(service, graph):
    claim, evidence, _, _ = _chain(graph)
    out = service.verify("proj", claim["claim_id"], evidence["evidence_id"], record=False)
    assert "record" not in out
    assert graph.list_claim_verifications("proj", claim["claim_id"]) == []


def test_model_analyzer_failure_raises_insufficient_eligible():
    # A raising analyzer is the model-failure path; the service must let it surface as an error
    # the caller can convert to INSUFFICIENT, and never fabricate a verdict.
    class _Cfg:
        model = "test-model"
        base_url = "http://127.0.0.1:1"

        def require_key(self):
            return "unused-key"

    from runtime.thesis.claim_verifier import ModelClaimAnalyzer

    analyzer = ModelClaimAnalyzer(_Cfg(), timeout=1.0)
    with pytest.raises(ModelAnalysisError):
        analyzer.analyze("claim", "evidence")

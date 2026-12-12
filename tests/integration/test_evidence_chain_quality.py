"""RC22: Evidence-chain quality validation at the service layer.

Proves the full claim->evidence->source->locator->verification chain against a
real SQLite store, including DOI normalisation, append-only verification and
honest trace completeness flags.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import EvidenceGraphService, VerificationError, DuplicateEntityError


@pytest.fixture()
def store(scratch: Path) -> Store:
    s = Store(scratch / "db_quality")
    try:
        yield s
    finally:
        s.close()


def test_full_evidence_chain_quality(store: Store):
    graph = EvidenceGraphService(store)
    project = "prj_quality"
    quote = "Systems that retain claim-to-source links improve verifiability."

    # 1. Claim with confidence (not self-declared verified)
    claim = graph.create_claim(
        project, "Structured evidence tracing improves research verifiability.",
        kind="finding", confidence=0.8, created_by="quality-e2e",
    )
    assert claim["claim_id"] and claim["confidence"] == 0.8

    # 2. Source with DOI 鈥?normalised and traceable
    source = graph.create_source(
        project, "pdf", title="Evidence-aware research systems",
        authors=["A. Researcher", "B. Scholar"], doi="10.1038/NATURE12373",
        year=2024, confidence=0.9,
    )
    assert source["doi"] == "10.1038/nature12373"

    # 3. Evidence with deterministic SHA256 quote digest
    evidence = graph.create_evidence(project, quote, created_by="quality-e2e")
    assert len(evidence["quote_sha256"]) == 64
    with pytest.raises(DuplicateEntityError):
        graph.create_evidence(project, quote, created_by="quality-e2e")  # deterministic dedupe

    # 4. Locator (page-level provenance)
    locator = graph.create_locator(project, source["source_id"], "page", page=7)
    assert locator["locator_id"]

    # 4b. DOI registry verification — required for a fully traced claim.
    # Only a real registry verdict can mark a source verified (method enforces this).
    verified_source = graph.set_source_doi_verification(
        project, source["source_id"], True, provider="crossref-quality-e2e"
    )
    assert verified_source["doi_verification"] == "verified"

    # 5. All links
    graph.link_evidence_source(project, evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator(project, evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence(project, claim["claim_id"], evidence["evidence_id"], "support")

    # 6. Honest verification: model cannot self-declare "verified"
    with pytest.raises(VerificationError):
        graph.verify_evidence(
            project, evidence["evidence_id"], status="verified",
            method="model", verifier="llm", detail={},
        )

    verification = graph.verify_evidence(
        project, evidence["evidence_id"], status="unverifiable",
        method="manual", verifier="quality-e2e", claim_id=claim["claim_id"],
        detail={"reason": "synthetic test source; DOI format checked only"},
    )
    assert verification["verification_id"]

    # 7. Full trace report 鈥?traced but NOT falsely verified
    trace = graph.trace_claim_to_source(project, claim["claim_id"])
    assert trace["hasEvidence"] is True
    assert trace["hasSource"] is True
    assert trace["hasLocator"] is True
    assert trace["fullyTraced"] is True
    assert trace["status"] in ("unverifiable", "unverified")

    # 8. Append-only verification history: rejected one is not persisted
    history = graph.list_verifications(project, claim_id=claim["claim_id"])
    ids = [v["verification_id"] for v in history]
    assert verification["verification_id"] in ids
    assert len(ids) == 1


def test_trace_reports_missing_locator_honestly(store: Store):
    graph = EvidenceGraphService(store)
    project = "prj_quality_missing"
    claim = graph.create_claim(project, "A claim without a locator must not appear fully traced.")
    source = graph.create_source(project, "web", title="Web source", url="https://example.org/paper")
    evidence = graph.create_evidence(project, "An excerpt without a page reference.")
    graph.link_evidence_source(project, evidence["evidence_id"], source["source_id"])
    graph.link_claim_evidence(project, claim["claim_id"], evidence["evidence_id"], "support")

    trace = graph.trace_claim_to_source(project, claim["claim_id"])
    assert trace["hasEvidence"] is True
    assert trace["hasSource"] is True
    assert trace["hasLocator"] is False
    assert trace["fullyTraced"] is False



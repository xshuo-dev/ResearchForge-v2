"""RC8 Intelligent Paper Revision: unit tests (offline, deterministic, real DB)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.evidence_graph import EvidenceGraphService, _now
from runtime.thesis.paper_reviser import (
    CLARIFY,
    FLAG,
    RevisionError,
    PaperReviser,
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
def reviser(graph: EvidenceGraphService) -> PaperReviser:
    return PaperReviser(graph, project_id="proj")


def _add_finding(graph, *, category, claim_id="", message="", severity="major") -> str:
    finding_id = f"fnd_{uuid.uuid4().hex[:10]}"
    with graph.transaction():
        graph._conn().execute(
            "INSERT INTO review_findings"
            " (finding_id, run_id, project_id, reviewer, category, severity, message,"
            "  claim_id, evidence_id, source_id, evidence_ref, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                finding_id, "rvw_seed", "proj", "evidence_reviewer", category, severity,
                message, claim_id, "", "", "", _now(),
            ),
        )
    return finding_id


DRAFT = (
    "The catalyst increases the reaction rate by 25 percent.\n"
    "All systems always scale linearly without exception.\n"
)


def _seed_claim(graph, text):
    claim = graph.create_claim("proj", text)
    return claim["claim_id"]


def test_revise_requires_project_id(graph):
    reviser = PaperReviser(graph, project_id="")
    with pytest.raises(RevisionError):
        reviser.revise("some text")


def test_revise_rejects_empty_draft(reviser):
    with pytest.raises(RevisionError):
        reviser.revise("   ", project_id="proj")


def test_no_findings_reports_no_changes(reviser, graph):
    result = reviser.revise(DRAFT, project_id="proj")
    assert result["state"] == "no_changes"
    assert result["actions"] == []
    assert result["runId"] == ""
    assert reviser.list_revisions("proj") == []
    assert reviser.list_versions("proj") == []


def test_assertion_finding_produces_clarify_action(reviser, graph):
    claim_id = _seed_claim(graph, "All systems always scale linearly without exception.")
    _add_finding(
        graph, category="assertion_not_established", claim_id=claim_id,
        message="assertion is stronger than the evidence",
    )
    result = reviser.revise(DRAFT, project_id="proj")

    assert result["state"] == "completed"
    assert len(result["actions"]) == 1
    action = result["actions"][0]
    assert action["actionType"] == CLARIFY
    assert action["category"] == "assertion_not_established"
    assert action["before"] == "All systems always scale linearly without exception."
    assert "assertion is stronger than the evidence" in action["after"]
    # The clarified assertion is injected into the revised draft.
    assert "assertion is stronger than the evidence" in _revised_text(result, reviser, graph)


def test_numeric_and_evidence_findings_are_flagged_only(reviser, graph):
    claim_id = _seed_claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    _add_finding(graph, category="numeric_inconsistency", claim_id=claim_id, message="value mismatch")
    _add_finding(graph, category="evidence_missing", claim_id=claim_id, message="no source")
    result = reviser.revise(DRAFT, project_id="proj")

    assert result["state"] == "completed"
    assert {a["actionType"] for a in result["actions"]} == {FLAG}
    assert len(result["actions"]) == 2
    # Flagged findings never rewrite the underlying numbers/evidence text.
    revised = _revised_text(result, reviser, graph)
    assert "The catalyst increases the reaction rate by 25 percent." in revised
    assert "value mismatch" in revised


def test_unknown_category_defaults_to_flag(reviser, graph):
    claim_id = _seed_claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    _add_finding(graph, category="some_new_category", claim_id=claim_id, message="new problem")
    result = reviser.revise(DRAFT, project_id="proj")
    assert result["actions"][0]["actionType"] == FLAG


def test_unmapped_finding_is_recorded_but_not_applied(reviser, graph):
    # Finding references a claim whose text is absent from the draft -> unmapped.
    _add_finding(graph, category="assertion_not_established", claim_id="claim_absent", message="orphan")
    result = reviser.revise(DRAFT, project_id="proj")
    assert result["state"] == "completed"
    assert len(result["actions"]) == 1
    action = result["actions"][0]
    assert action["before"] == ""
    assert action["after"] == ""
    # Revised text is unchanged from the original.
    revised = _revised_text(result, reviser, graph)
    assert revised == DRAFT
    assert result["diff"] == ""


def test_version_chain_preserves_original(reviser, graph):
    claim_id = _seed_claim(graph, "All systems always scale linearly without exception.")
    _add_finding(graph, category="assertion_not_established", claim_id=claim_id, message="scope")
    result = reviser.revise(DRAFT, project_id="proj")

    versions = reviser.list_versions("proj")
    assert len(versions) == 2
    original = versions[0]
    revised_version = versions[1]
    assert original["parent_version_id"] == ""
    assert revised_version["parent_version_id"] == original["version_id"]
    assert result["versionId"] == revised_version["version_id"]
    assert result["parentVersionId"] == original["version_id"]
    # Diff is a real before/after diff.
    assert result["diff"].splitlines()[0].startswith("---")


def test_original_version_content_is_preserved_verbatim(reviser, graph):
    claim_id = _seed_claim(graph, "All systems always scale linearly without exception.")
    _add_finding(graph, category="assertion_not_established", claim_id=claim_id, message="scope")
    result = reviser.revise(DRAFT, project_id="proj")

    versions = reviser.list_versions("proj")
    original_id = versions[0]["version_id"]
    assert reviser.get_version_text("proj", original_id) == DRAFT
    assert versions[0]["content_sha256"] != versions[1]["content_sha256"]

    with pytest.raises(RevisionError):
        reviser.get_version_text("proj", "rvv_does_not_exist")


def test_get_and_list_revisions(reviser, graph):
    claim_id = _seed_claim(graph, "All systems always scale linearly without exception.")
    _add_finding(graph, category="assertion_not_established", claim_id=claim_id, message="scope")
    result = reviser.revise(DRAFT, project_id="proj", review_run_id="rvw_1")

    stored = reviser.get_revision("proj", result["runId"])
    assert stored["state"] == "completed"
    assert stored["reviewRunId"] == "rvw_1"
    assert stored["versionCount"] == 2
    assert len(stored["actions"]) == 1
    assert len(stored["versions"]) == 2

    listed = reviser.list_revisions("proj")
    assert len(listed) == 1
    assert listed[0]["runId"] == result["runId"]

    with pytest.raises(RevisionError):
        reviser.get_revision("proj", "rev_does_not_exist")


def test_re_verification_records_claim_verification(reviser, graph):
    claim_id = _seed_claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    source = graph.create_source("proj", "pdf", title="Paper", doi="10.9/x")
    evidence = graph.create_evidence("proj", "The catalyst increases the reaction rate by 25 percent.")
    locator = graph.create_locator("proj", source["source_id"], "page", page=1)
    graph.link_evidence_source("proj", evidence["evidence_id"], source["source_id"])
    graph.link_evidence_locator("proj", evidence["evidence_id"], locator["locator_id"])
    graph.link_claim_evidence("proj", claim_id, evidence["evidence_id"], "support")

    _add_finding(graph, category="evidence_missing", claim_id=claim_id, message="no source")
    result = reviser.revise(DRAFT, project_id="proj")

    assert result["reVerified"] == 1
    assert result["reEvaluated"] is True
    # A real claim-verification record was appended by the re-verify step.
    verifications = graph.list_claim_verifications("proj", claim_id)
    assert len(verifications) >= 1


def test_re_verify_can_be_disabled(reviser, graph):
    claim_id = _seed_claim(graph, "The catalyst increases the reaction rate by 25 percent.")
    source = graph.create_source("proj", "pdf", title="Paper", doi="10.9/x")
    evidence = graph.create_evidence("proj", "The catalyst increases the reaction rate by 25 percent.")
    graph.link_evidence_source("proj", evidence["evidence_id"], source["source_id"])
    graph.link_claim_evidence("proj", claim_id, evidence["evidence_id"], "support")
    _add_finding(graph, category="evidence_missing", claim_id=claim_id, message="no source")

    result = reviser.revise(DRAFT, project_id="proj", re_verify=False)
    assert result["reVerified"] == 0
    assert result["reEvaluated"] is False
    assert graph.list_claim_verifications("proj", claim_id) == []


def _revised_text(result, reviser, graph):
    return reviser.get_version_text("proj", result["versionId"])

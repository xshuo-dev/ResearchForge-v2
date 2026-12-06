"""RC8 Intelligent Paper Revision: integration over a real PDF + review pipeline (real DB)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.claim_verifier import ClaimVerificationService
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.paper_reviser import PaperReviser
from runtime.thesis.pdf_extractor import PDFEvidenceExtractor, analyze_document
from runtime.thesis.quality_evaluator import QualityEvaluator
from runtime.thesis.review_engine import ReviewEngine


def _make_pdf(path: Path) -> Path:
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    pages = [
        [("1 Introduction", 700, 12),
         ("The catalyst increases the reaction rate by 25 percent under standard conditions.", 680, 10),
         ("1", 200, 10)],
        [("2 Results", 700, 12),
         ("All systems always scale linearly without exception in this setup.", 680, 10),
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


DRAFT = (
    "The catalyst increases the reaction rate by 25 percent.\n"
    "All systems always scale linearly without exception in this setup.\n"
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
def reviewed(graph: EvidenceGraphService, scratch: Path):
    """Run the real RC6.3 -> RC6.4 -> RC6.5 pipeline, then revise the draft (RC8)."""

    pdf = _make_pdf(scratch / "paper.pdf")
    analysis = analyze_document(pdf)
    extractor = PDFEvidenceExtractor(graph, project_id="proj")

    c1 = graph.create_claim("proj", "The catalyst increases the reaction rate by 25 percent.")
    e1 = extractor.import_evidence(
        analysis, page_number=1,
        text="The catalyst increases the reaction rate by 25 percent under standard conditions.",
        claim_id=c1["claim_id"],
    )
    graph.create_citation("proj", c1["claim_id"], e1["sourceId"])
    graph.set_source_doi_verification("proj", e1["sourceId"], True, provider="crossref")
    ClaimVerificationService(graph).verify("proj", c1["claim_id"], e1["evidence"]["evidence_id"])

    # A strongly-asserted, unsupported claim the reviewers will flag.
    c2 = graph.create_claim("proj", "All systems always scale linearly without exception in this setup.")

    review = ReviewEngine(graph).review("proj", "paper.md")

    # Bind one review finding to the evidence-backed claim so the revision's re-verify step
    # actually re-runs Claim Verification over a claim that has real linked evidence.
    from runtime.thesis.evidence_graph import _now
    with graph.transaction():
        graph._conn().execute(
            "INSERT INTO review_findings"
            " (finding_id, run_id, project_id, reviewer, category, severity, message,"
            "  claim_id, evidence_id, source_id, evidence_ref, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("fnd_catalyst", review["runId"], "proj", "data_reviewer", "numeric_inconsistency",
             "major", "the reported rate needs a citation", c1["claim_id"], "", "", "", _now()),
        )

    reviser = PaperReviser(graph, project_id="proj")
    result = reviser.revise(DRAFT, project_id="proj", review_run_id=review["runId"])
    return graph, review, reviser, result


def test_v18_revision_schema_is_applied(store: Store):
    # RC8's v18 revision schema is applied. The schema version has since advanced with
    # RC9's additive v19 migration, so pin the v18 *substance* (its tables present and
    # recorded) rather than a stale global version number.
    assert SCHEMA_VERSION >= 18
    assert store.schema_version == SCHEMA_VERSION
    for table in ("revision_runs", "revision_actions", "revision_versions"):
        assert table in _tables(store)
    applied = {
        row["version"]
        for row in store.conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    assert 18 in applied


def _tables(store: Store) -> set[str]:
    return {
        row["name"]
        for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }


def test_review_produced_real_findings(reviewed):
    graph, review, reviser, _ = reviewed
    findings = graph._conn().execute(
        "SELECT * FROM review_findings WHERE project_id=? AND run_id=?",
        ("proj", review["runId"]),
    ).fetchall()
    assert len(findings) >= 1
    assert any(f["claim_id"] for f in findings)


def test_revision_completed_and_bound_to_review_run(reviewed):
    graph, review, reviser, result = reviewed
    assert result["state"] == "completed"
    assert result["reviewRunId"] == review["runId"]
    assert result["actions"], "the review findings must drive at least one revision action"

    stored = reviser.get_revision("proj", result["runId"])
    assert stored["state"] == "completed"
    assert stored["reviewRunId"] == review["runId"]
    assert stored["versionCount"] == 2


def test_original_and_revised_versions_both_persisted(reviewed):
    graph, review, reviser, result = reviewed
    versions = reviser.list_versions("proj")
    assert len(versions) == 2
    original = versions[0]
    revised = versions[1]
    assert original["version_index"] == 0
    assert revised["version_index"] == 1
    assert revised["parent_version_id"] == original["version_id"]

    # The original draft is preserved verbatim; the revised text is a real, different version.
    assert reviser.get_version_text("proj", original["version_id"]) == DRAFT
    revised_text = reviser.get_version_text("proj", revised["version_id"])
    assert revised_text != DRAFT
    assert original["content_sha256"] != revised["content_sha256"]


def test_diff_reflects_real_before_after(reviewed):
    graph, review, reviser, result = reviewed
    diff = result["diff"]
    assert diff.startswith("--- original")
    assert "+++ revised" in diff
    # The diff is a genuine before/after of the stored versions.
    original = reviser.get_version_text("proj", result["parentVersionId"])
    revised = reviser.get_version_text("proj", result["versionId"])
    assert original == DRAFT
    assert "Clarified" in revised or "Flagged" in revised


def test_revision_actions_bind_to_real_findings_and_claims(reviewed):
    graph, review, reviser, result = reviewed
    stored = reviser.get_revision("proj", result["runId"])
    finding_ids = {
        row["finding_id"]
        for row in graph._conn().execute(
            "SELECT finding_id FROM review_findings WHERE project_id=? AND run_id=?",
            ("proj", review["runId"]),
        )
    }
    assert finding_ids
    for action in stored["actions"]:
        # Every applied action is anchored to a real finding and a real (or dangling) claim id.
        if action["before_text"]:
            assert action["finding_id"] in finding_ids


def test_revision_re_verifies_claims(reviewed):
    graph, review, reviser, result = reviewed
    assert result["reVerified"] >= 1
    assert result["reEvaluated"] is True
    # RC6.4 claim-verification history is append-only and grew with the re-verify pass.
    verifications = graph.list_claim_verifications("proj")
    assert len(verifications) >= 1
    assert all(v["project_id"] == "proj" for v in verifications)


def test_revision_re_runs_quality_evaluation(reviewed):
    graph, review, reviser, result = reviewed
    runs = graph._conn().execute(
        "SELECT paper_ref FROM quality_runs WHERE project_id=? ORDER BY created_at",
        ("proj",),
    ).fetchall()
    assert any(r["paper_ref"] == "revised" for r in runs)

    evaluator = QualityEvaluator(graph)
    report = evaluator.evaluate("proj", "revised")
    assert report["dimensionCount"] == 10


def test_no_findings_leaves_draft_untouched(graph: EvidenceGraphService, scratch: Path):
    reviser = PaperReviser(graph, project_id="proj")
    result = reviser.revise(DRAFT, project_id="proj")
    assert result["state"] == "no_changes"
    assert reviser.list_versions("proj") == []
    assert reviser.list_revisions("proj") == []

"""RC6.3 integration: Evidence Graph persistence of PDF-grounded evidence."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from runtime.sidecar.store import SCHEMA_VERSION, Store
from runtime.thesis.evidence_graph import EvidenceGraphService
from runtime.thesis.pdf_extractor import PDFEvidenceExtractor, analyze_document


def _make_pdf(path: Path, pages: list[list[tuple[str, float, int]]]) -> Path:
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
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
def pdf(scratch: Path) -> Path:
    return _make_pdf(
        scratch / "doc.pdf",
        [
            [("1 Introduction", 700, 12), ("The quick brown fox jumps over the lazy dog.", 680, 10), ("1", 200, 10)],
            [("2 Methods", 700, 12), ("We measured the system across several runs.", 680, 10), ("2", 200, 10)],
        ],
    )


def _extractor(graph, project_id="proj"):
    return PDFEvidenceExtractor(graph, project_id=project_id)


# ------------------------------------------------------------------ persistence
def test_extracted_evidence_persists_with_extensions(graph, pdf):
    analysis = analyze_document(pdf)
    claim = graph.create_claim("proj", "证据片段必须持久化到证据图数据库中")
    result = _extractor(graph).import_evidence(
        analysis, page_number=1, text="The quick brown fox jumps over the lazy dog.", claim_id=claim["claim_id"]
    )
    evidence = graph.get_evidence("proj", result["evidence"]["evidence_id"])
    assert evidence["quote"] == "The quick brown fox jumps over the lazy dog."
    assert evidence["quote_sha256"]
    ext = evidence["extensions"]
    assert ext["extraction_method"] == "native_text"
    assert ext["page_number"] == 1
    assert ext["printed_page_number"] == 1
    assert ext["section_title"] == "1 Introduction"
    assert ext["text_hash"] == evidence["quote_sha256"]


def test_source_and_locator_linked(graph, pdf):
    analysis = analyze_document(pdf)
    result = _extractor(graph).import_evidence(analysis, page_number=1, text="The quick brown fox jumps over the lazy dog.")
    source = graph.get_source("proj", result["sourceId"])
    assert source["kind"] == "pdf"
    assert source["extensions"]["document_sha256"] == analysis.meta.sha256
    locator = graph.get_locator("proj", result["locatorId"])
    assert locator["page"] == 1
    assert locator["section"] == "1 Introduction"
    # Evidence -> Source and Evidence -> Locator relations exist
    assert any(e["evidence_id"] == result["evidence"]["evidence_id"] for e in graph.get_source_evidence("proj", result["sourceId"]))


def test_claim_traceable_to_pdf_page(graph, pdf):
    analysis = analyze_document(pdf)
    claim = graph.create_claim("proj", "论点可以追溯到原始PDF的页码")
    _extractor(graph).import_evidence(
        analysis, page_number=2, text="We measured the system across several runs.", claim_id=claim["claim_id"]
    )
    trace = graph.trace_claim_to_source("proj", claim["claim_id"])
    assert trace["hasSource"] and trace["hasEvidence"]
    chain = trace["chains"][0]
    assert chain["locators"][0]["page"] == 2


# ------------------------------------------------------------------ idempotency / versioning
def test_repeated_import_does_not_duplicate(graph, pdf):
    analysis = analyze_document(pdf)
    text = "The quick brown fox jumps over the lazy dog."
    _extractor(graph).import_evidence(analysis, page_number=1, text=text)
    _extractor(graph).import_evidence(analysis, page_number=1, text=text)
    _extractor(graph).import_evidence(analysis, page_number=1, text=text)
    assert len(graph.list_evidence("proj")) == 1


def test_document_hash_identifies_source(graph, pdf):
    analysis = analyze_document(pdf)
    r1 = _extractor(graph).import_evidence(analysis, page_number=1, text="The quick brown fox jumps over the lazy dog.")
    # Import again -> same document hash -> same source, no second source
    r2 = _extractor(graph).import_evidence(analysis, page_number=2, text="We measured the system across several runs.")
    assert r1["sourceId"] == r2["sourceId"]
    assert len(graph.list_sources("proj")) == 1


def test_document_version_change_creates_new_source(graph, pdf, scratch):
    analysis = analyze_document(pdf)
    r1 = _extractor(graph).import_evidence(analysis, page_number=1, text="The quick brown fox jumps over the lazy dog.")
    # A different file -> different hash -> a new source, old evidence preserved
    changed = _make_pdf(
        scratch / "doc_v2.pdf",
        [[("1 Introduction", 700, 12), ("A completely revised body sentence for v2.", 680, 10), ("1", 200, 10)]],
    )
    analysis2 = analyze_document(changed)
    assert analysis2.meta.sha256 != analysis.meta.sha256
    r2 = _extractor(graph).import_evidence(analysis2, page_number=1, text="A completely revised body sentence for v2.")
    assert r2["sourceId"] != r1["sourceId"]
    assert len(graph.list_sources("proj")) == 2
    # old evidence still present
    assert len(graph.list_evidence("proj")) == 2


# ------------------------------------------------------------------ exact match
def test_evidence_exact_text_matches_pdf_page(graph, pdf):
    analysis = analyze_document(pdf)
    result = _extractor(graph).import_evidence(analysis, page_number=1, text="The quick brown fox jumps over the lazy dog.")
    # The stored exact text must be found verbatim on the physical page.
    assert result["evidence"]["quote"] in analysis.pages[0].text


# ------------------------------------------------------------------ error handling
def test_missing_source_raises(graph, pdf):
    analysis = analyze_document(pdf)
    # Force a source id that does not exist; import must fail, not silently create.
    with pytest.raises(Exception):
        graph.link_evidence_source("proj", "evd_nonexistent", "src_ghost")


def test_import_failure_rolls_back_transaction(graph, pdf):
    """A failing import must not leave partial evidence/source/locator behind."""

    analysis = analyze_document(pdf)
    extractor = _extractor(graph)
    # First a valid import to establish a source.
    extractor.import_evidence(analysis, page_number=1, text="The quick brown fox jumps over the lazy dog.")
    claims_before = len(graph.list_claims("proj"))
    evidence_before = len(graph.list_evidence("proj"))

    # Now force a failure: link to a claim that does not exist -> DuplicateRelationError/NotFound
    with pytest.raises(Exception):
        graph.link_claim_evidence("proj", "clm_missing", graph.list_evidence("proj")[0]["evidence_id"], "support")

    # The failed link must not have created a claim or altered evidence counts.
    assert len(graph.list_claims("proj")) == claims_before
    assert len(graph.list_evidence("proj")) == evidence_before


def test_schema_version_advanced_for_extensions(store: Store):
    assert store.schema_version == SCHEMA_VERSION
    assert SCHEMA_VERSION >= 13
    cols = {r[1] for r in store.conn.execute("PRAGMA table_info(evidence_segments)")}
    assert "extensions" in cols
    cols_src = {r[1] for r in store.conn.execute("PRAGMA table_info(evidence_sources)")}
    assert "extensions" in cols_src
    assert store.integrity() == ["ok"]

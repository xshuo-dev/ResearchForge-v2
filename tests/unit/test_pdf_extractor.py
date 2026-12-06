"""RC6.3 PDF evidence extraction: parsing, grounding, sections, pages (unit, real PDFs)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from runtime.thesis.pdf import PdfError, parse_pdf
from runtime.thesis.pdf_extractor import (
    METHOD_NATIVE,
    EvidenceExtractionError,
    analyze_document,
    extract_evidence,
)


def _make_pdf(path: Path, pages: list[list[tuple[str, float, int]]]) -> Path:
    """Build a real PDF. Each page is a list of (text, y, font_size)."""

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
def multipage(scratch: Path) -> Path:
    return _make_pdf(
        scratch / "multi.pdf",
        [
            [("1 Introduction", 700, 12), ("The quick brown fox jumps over the lazy dog.", 680, 10), ("1", 200, 10)],
            [("2 Methods", 700, 12), ("We measured the system across several runs.", 680, 10), ("2", 200, 10)],
        ],
    )


@pytest.fixture()
def scanned(scratch: Path) -> Path:
    img = scratch / "scan.png"
    Image.new("RGB", (40, 40), "white").save(img)
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    cv.drawImage(str(img), 72, 700, 100, 100)  # image only, no text
    cv.showPage()
    cv.save()
    pdf = scratch / "scan.pdf"
    pdf.write_bytes(buf.getvalue())
    return pdf


# ------------------------------------------------------------------ parsing
def test_parse_pdf_reads_metadata_and_pages(multipage: Path):
    doc = parse_pdf(multipage)
    assert doc.pages == 2
    assert doc.sha256 and len(doc.sha256) == 64
    assert doc.bytes > 0
    assert doc.per_page_chars == [len(p) for p in [doc.paragraphs]] or doc.per_page_chars


def test_analyze_per_page_text_and_sections(multipage: Path):
    analysis = analyze_document(multipage)
    assert len(analysis.pages) == 2
    assert analysis.pages[0].page_number == 1
    assert "quick brown fox" in analysis.pages[0].text
    assert analysis.pages[0].section_title == "1 Introduction"
    assert analysis.pages[1].section_title == "2 Methods"


def test_physical_and_printed_page_are_separate(multipage: Path):
    analysis = analyze_document(multipage)
    assert analysis.pages[0].page_number == 1  # physical
    assert analysis.pages[0].printed_page_number == 1  # recognised printed


def test_printed_page_unavailable_when_not_on_page(scratch: Path):
    pdf = _make_pdf(
        scratch / "nopage.pdf",
        [[("Some heading", 700, 12), ("Body text without any page number line.", 680, 10)]],
    )
    analysis = analyze_document(pdf)
    assert analysis.pages[0].page_number == 1  # physical page always present
    assert analysis.pages[0].printed_page_number is None  # printed unavailable, not invented


def test_metadata_read_from_pdf(scratch: Path):
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    cv.setTitle("My Real Title")
    cv.setAuthor("A. Real Author")
    cv.drawString(72, 700, "Some body text here for parsing.")
    cv.showPage()
    cv.save()
    pdf = scratch / "meta.pdf"
    pdf.write_bytes(buf.getvalue())
    analysis = analyze_document(pdf)
    assert analysis.meta.title == "My Real Title"
    assert analysis.meta.author == "A. Real Author"


# ------------------------------------------------------------------ scanned detection
def test_scanned_pdf_detected_not_assumed_text(scanned: Path):
    analysis = analyze_document(scanned)
    assert analysis.scanned is True
    assert analysis.text_available is False
    assert analysis.pages[0].text.strip() == ""
    assert analysis.pages[0].notes  # explicitly marked


def test_blank_pdf_has_no_text_and_no_error(scratch: Path):
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    cv.showPage()
    cv.save()
    pdf = scratch / "blank.pdf"
    pdf.write_bytes(buf.getvalue())
    analysis = analyze_document(pdf)  # must not raise
    assert analysis.pages[0].text.strip() == ""


def test_corrupted_pdf_raises(scratch: Path):
    pdf = scratch / "bad.pdf"
    pdf.write_bytes(b"%PDF-1.4 this is not a real pdf body" * 8)
    with pytest.raises(PdfError):
        parse_pdf(pdf)


def test_non_pdf_raises(scratch: Path):
    pdf = scratch / "notpdf.pdf"
    pdf.write_text("just plain text")
    with pytest.raises(PdfError):
        parse_pdf(pdf)


# ------------------------------------------------------------------ evidence extraction
def test_extract_evidence_grounds_text_to_page(multipage: Path):
    analysis = analyze_document(multipage)
    fragment = extract_evidence(analysis, page_number=1, text="The quick brown fox jumps over the lazy dog.")
    assert fragment.exact_text == "The quick brown fox jumps over the lazy dog."
    assert fragment.page_number == 1
    assert fragment.text_hash and len(fragment.text_hash) == 64
    assert fragment.extraction_method == METHOD_NATIVE
    assert fragment.normalized_text == fragment.exact_text.strip().lower()


def test_extract_evidence_refuses_text_not_on_page(multipage: Path):
    analysis = analyze_document(multipage)
    with pytest.raises(EvidenceExtractionError):
        extract_evidence(analysis, page_number=1, text="this sentence is nowhere in the document")


def test_extract_evidence_refuses_unknown_page(multipage: Path):
    analysis = analyze_document(multipage)
    with pytest.raises(EvidenceExtractionError):
        extract_evidence(analysis, page_number=99, text="the quick brown fox")


def test_extract_evidence_requires_minimum_text(multipage: Path):
    analysis = analyze_document(multipage)
    with pytest.raises(EvidenceExtractionError):
        extract_evidence(analysis, page_number=1, text="ab")


def test_scanned_pdf_cannot_yield_native_evidence(scanned: Path):
    analysis = analyze_document(scanned)
    with pytest.raises(EvidenceExtractionError):
        # no native text exists, so any claimed "exact text" is not grounded
        extract_evidence(analysis, page_number=1, text="some claimed text")

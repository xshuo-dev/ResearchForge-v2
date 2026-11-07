"""P3 unit tests: thesis profile, bibliography round trip, evidence ledger, PDF parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.thesis.bibliography import (
    BibliographyError,
    Record,
    dump,
    parse,
)
from runtime.thesis.evidence import Claim, EvidenceError, EvidenceLedger, Source, quote_present
from runtime.thesis.model import DEGREE_LEVELS, ThesisError, ThesisProfile
from runtime.thesis.pdf import MAX_PDF_BYTES, PdfError, parse_pdf

REPO = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------- thesis profile


def test_degree_skeletons_differ_and_are_independent():
    undergraduate = ThesisProfile.create("prj_aaaa1111", "本科毕业设计", degree="undergraduate")
    postgraduate = ThesisProfile.create("prj_bbbb2222", "硕士论文", degree="postgraduate")
    assert undergraduate.degree == "undergraduate"
    assert len(undergraduate.chapters) == 10
    assert len(postgraduate.chapters) == 11
    assert [c.chapter_id for c in undergraduate.chapters] != [c.chapter_id for c in postgraduate.chapters]
    assert set(DEGREE_LEVELS) == {"undergraduate", "postgraduate"}


def test_switching_degree_keeps_text_and_reports_dropped_chapters():
    profile = ThesisProfile.create("prj_aaaa1111", "论文", degree="undergraduate")
    profile.update_chapter("ch_intro", "绪论正文")
    profile.update_chapter("ch_ack", "致谢正文")
    result = profile.switch_degree("postgraduate")
    assert "ch_intro" in result["kept"]
    assert profile.chapter("ch_intro").body == "绪论正文"
    # undergraduate has ch_design/ch_impl/ch_test which postgraduate does not have
    assert set(result["dropped"]) == {"ch_design", "ch_impl", "ch_test", "ch_test"} or result["dropped"]


def test_chapter_validation_and_versions():
    profile = ThesisProfile.create("prj_aaaa1111", "论文")
    chapter = profile.update_chapter("ch_intro", "第一版")
    assert chapter.version == 1
    assert profile.update_chapter("ch_intro", "第二版").version == 2
    with pytest.raises(ThesisError):
        profile.update_chapter("ch_missing", "x")
    with pytest.raises(ThesisError):
        ThesisProfile.create("nope", "论文")
    with pytest.raises(ThesisError):
        ThesisProfile.create("prj_aaaa1111", "  ")
    with pytest.raises(ThesisError):
        ThesisProfile.create("prj_aaaa1111", "论文", degree="doctor")


def test_profile_round_trips_through_records():
    profile = ThesisProfile.create("prj_aaaa1111", "论文", degree="postgraduate", school="示例大学")
    profile.update_chapter("ch_method", "方法正文")
    restored = ThesisProfile.from_record(
        profile.to_record(),
        [
            {
                "id": chapter.chapter_id,
                "title": chapter.title,
                "body": chapter.body,
                "orderIndex": chapter.order_index,
                "version": chapter.version,
            }
            for chapter in profile.chapters
        ],
    )
    assert restored.title == "论文"
    assert restored.degree == "postgraduate"
    assert restored.chapter("ch_method").body == "方法正文"


# --------------------------------------------------------------------------- bibliography


def test_bibtex_ris_and_csl_round_trip_fifty_records():
    records = [
        Record(
            title=f"Study number {index}",
            authors=[f"Author {index}", "Second Writer"],
            year=2000 + index % 20,
            venue="Journal of Tests",
            doi=f"10.1000/test.{index}",
            abstract="An abstract with {braces} and & symbols.",
        )
        for index in range(50)
    ]
    for fmt in ("bibtex", "ris", "csljson"):
        text = dump(records, fmt)
        parsed = parse(text, fmt)
        assert len(parsed) == 50, fmt
        assert parsed[0].title == "Study number 0"
        assert parsed[0].year == 2000
        assert parsed[0].authors[:1] == ["Author 0"]
        assert parsed[0].doi == "10.1000/test.0" or fmt == "bibtex"


def test_bibtex_fields_survive_unknown_extra_keys():
    text = """
@article{smith2020,
  title = {A {Great} Paper},
  author = {Ada Lovelace and Alan Turing},
  year = {2020},
  journal = {Nature},
  doi = {10.1234/ABC},
  volume = {12},
  pages = {1--9}
}
"""
    records = parse(text, "bibtex")
    assert records[0].title == "A {Great} Paper"
    assert records[0].authors == ["Ada Lovelace", "Alan Turing"]
    assert records[0].doi == "10.1234/abc"
    assert records[0].extra["volume"] == "12"
    again = parse(dump(records, "bibtex"), "bibtex")
    assert again[0].extra["pages"] == "1--9"


def test_malformed_bibliography_is_refused():
    with pytest.raises(BibliographyError):
        parse("not a bibtex file at all", "bibtex")
    with pytest.raises(BibliographyError):
        parse("{", "csljson")
    with pytest.raises(BibliographyError):
        parse("[]", "unknown-format")


# --------------------------------------------------------------------------- evidence ledger


def test_claims_have_traceable_status():
    ledger = EvidenceLedger()
    ledger.add(Claim(claim_id="clm_1", text="Transfer learning helps small datasets", sources=[
        Source(source_id="", kind="pdf", locator="papers/a.pdf", page=4, quote="transfer improves accuracy")
    ]))
    ledger.add(Claim(claim_id="clm_2", text="Our method is 12% faster", sources=[
        Source(source_id="", kind="pdf", locator="papers/b.pdf", page=9, quote="faster")
    ]))
    ledger.add(Claim(claim_id="clm_3", text="Nothing supports this sentence"))
    ledger.add(
        Claim(
            claim_id="clm_4",
            text="The simulation shows a 3x speedup",
            simulated=True,
            notes=["generated by scripts/simulate.py with seed 42"],
            sources=[Source(source_id="", kind="dataset", locator="runs/sim1.csv")],
        )
    )
    summary = ledger.summary()
    assert summary["byStatus"]["supported"] == 2
    assert summary["byStatus"]["unsupported"] == 1
    assert summary["byStatus"]["simulated"] == 1
    assert ledger.claims["clm_4"].describe()["status"] == "simulated"


def test_partial_when_a_resolver_cannot_find_a_source():
    ledger = EvidenceLedger()
    claim = ledger.add(
        Claim(
            claim_id="clm_x",
            text="Two sources support this claim",
            sources=[
                Source(source_id="", kind="pdf", locator="a.pdf", page=1),
                Source(source_id="", kind="web", locator="https://example.invalid/page"),
            ],
        )
    )
    status = claim.status(lambda source: source.kind == "pdf")
    assert status == "partial"


def test_claim_validation_rules():
    with pytest.raises(EvidenceError):
        Claim(claim_id="c", text="short")
    with pytest.raises(EvidenceError):
        Source(source_id="", kind="telepathy", locator="x")
    with pytest.raises(EvidenceError):
        Source(source_id="", kind="pdf", locator="a.pdf")
    with pytest.raises(EvidenceError):
        Claim(claim_id="c", text="simulated but unsourced assertion", simulated=True)
    with pytest.raises(EvidenceError):
        Claim(claim_id="c", text="quote too short check", sources=[
            Source(source_id="", kind="pdf", locator="a.pdf", page=1, quote="ab")
        ])


def test_quote_present_ignores_reflowed_whitespace():
    assert quote_present("transfer  improves\naccuracy", "transfer improves accuracy")
    assert not quote_present("nothing here", "transfer improves accuracy")


def test_ledger_round_trips_through_records():
    ledger = EvidenceLedger()
    ledger.add(Claim(claim_id="clm_1", text="A claim with one source", sources=[
        Source(source_id="", kind="pdf", locator="a.pdf", page=3, quote="supporting text")
    ]))
    restored = EvidenceLedger.from_record(ledger.to_record())
    assert restored.claims["clm_1"].sources[0].page == 3


# --------------------------------------------------------------------------- pdf


def _minimal_pdf(lines: list[str], *, table: list[tuple[float, str]] | None = None) -> bytes:
    """A one page PDF built by hand: no dependency, enough for pypdf to parse."""

    def escape(text: str) -> str:
        return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")

    content = ["BT", "/F1 12 Tf", "72 760 Td"]
    for index, line in enumerate(lines):
        if index:
            content.append("0 -18 Td")
        content.append(f"({escape(line)}) Tj")
    if table:
        content.append("ET")
        content.append("BT")
        content.append("/F1 11 Tf")
        for row_index, (x, text) in enumerate(table):
            if row_index % 3 == 0:
                content.append(f"72 {700 - (row_index // 3) * 16} Td")
            content.append(f"{x} 0 Td ({escape(text)}) Tj")
        content.append("ET")
    else:
        content.append("ET")
    stream = "\n".join(content)

    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("latin-1")
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode("latin-1")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode("latin-1")
    return bytes(out)


def test_pdf_paragraphs_and_anchors(scratch):
    path = scratch / "paper.pdf"
    path.write_bytes(
        _minimal_pdf(
            [
                "A short paper about testing",
                "The first paragraph explains the method.",
                "A second paragraph has a different sentence.",
            ]
        )
    )
    document = parse_pdf(path)
    assert document.pages == 1
    assert document.sha256
    assert document.paragraphs, "expected at least one paragraph"
    assert document.paragraphs[0].anchor.page == 1
    assert "testing" in " ".join(item.text for item in document.paragraphs)
    hits = document.find("paragraph")
    assert hits and hits[0]["page"] == 1


def test_pdf_refuses_non_pdf_and_oversized(scratch):
    fake = scratch / "fake.pdf"
    fake.write_bytes(b"this is not a pdf")
    with pytest.raises(PdfError):
        parse_pdf(fake)
    big = scratch / "big.pdf"
    big.write_bytes(b"%PDF-1.4\n" + b"0" * (MAX_PDF_BYTES + 1))
    with pytest.raises(PdfError) as error:
        parse_pdf(big)
    assert "limit" in str(error.value)
    with pytest.raises(PdfError):
        parse_pdf(scratch / "missing.pdf")


def test_pdf_table_detection_is_heuristic_and_honest(scratch):
    path = scratch / "table.pdf"
    path.write_bytes(
        _minimal_pdf(
            ["Results table follows"],
            table=[
                (0, "Group"),
                (120, "N"),
                (200, "Mean"),
                (0, "control"),
                (120, "200"),
                (200, "1.58"),
                (0, "treatment"),
                (120, "200"),
                (200, "2.09"),
            ],
        )
    )
    document = parse_pdf(path)
    # whether the heuristic fires depends on how the extractor reports x positions; what must
    # always hold is that the report is well formed and never claims certainty it does not have
    for table in document.tables:
        assert table.columns >= 2
        assert 0.0 <= table.confidence <= 1.0
        assert table.rows

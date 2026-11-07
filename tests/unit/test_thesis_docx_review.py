"""P3 tests: school templates, Word export and fallback, numbering, review and integrity."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import Cm, Pt

from runtime.thesis import docx as docx_module
from runtime.thesis.docx import DOCX_AVAILABLE, export, read_template
from runtime.thesis.model import ThesisProfile, ThesisError
from runtime.thesis.numbering import collect as collect_numbering


def build_template(path: Path) -> Path:
    document = Document()
    section = document.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.5)
    section.left_margin = Cm(3.0)
    style = document.styles.add_style("正文", WD_STYLE_TYPE.PARAGRAPH)
    style.font.name = "Times New Roman"
    style.font.size = Pt(12)
    document.add_paragraph("模板占位段落")
    document.save(str(path))
    return path


def sample_profile() -> ThesisProfile:
    profile = ThesisProfile.create(
        "prj_abcd1234", "基于对比学习的短文本分类", degree="undergraduate", school="示例大学", discipline="计算机科学"
    )
    profile.update_chapter("ch_abstract", "本文研究短文本分类。")
    profile.update_chapter(
        "ch_intro",
        "如图 1 所示，问题很明显。\n\n图 1: 研究框架\n\n我们在 (2021) 的基础上改进。",
    )
    return profile


def test_template_is_read_from_real_docx(scratch):
    template_path = build_template(scratch / "school.docx")
    template = read_template(template_path)
    assert template.sha256
    # Word stores page geometry in EMU and rounds, so compare with a tolerance
    assert abs(template.page["widthEmu"] - Cm(21.0).emu) < Cm(0.05).emu
    assert template.body_style == "正文"
    assert any(name.startswith("Heading") for name in template.styles) or template.notes
    assert template.describe()["bodyStyle"] == "正文"


def test_template_rejects_garbage_and_missing(scratch):
    bad = scratch / "bad.docx"
    bad.write_bytes(b"definitely not a zip")
    with pytest.raises(ThesisError):
        read_template(bad)
    with pytest.raises(ThesisError):
        read_template(scratch / "nope.docx")


@pytest.mark.skipif(not DOCX_AVAILABLE, reason="python-docx is not installed")
def test_export_writes_a_real_docx_with_outline_and_bibliography(scratch):
    template = read_template(build_template(scratch / "school.docx"))
    result = export(
        sample_profile(),
        scratch / "out",
        bibliography=[{"title": "A Paper", "authors": ["Ada"], "year": 2021, "venue": "Nature"}],
        evidence={"claims": [{"text": "短文本分类需要对比学习", "status": "supported"}]},
        template=template,
    )
    assert result.format == "docx"
    assert result.fallback is False
    assert result.bytes > 10_000
    target = Path(result.path)
    assert target.exists()
    with zipfile.ZipFile(target) as bundle:
        document_xml = bundle.read("word/document.xml").decode("utf-8")
    assert "基于对比学习的短文本分类" in document_xml
    assert "图 1" in document_xml  # the chapter body (with its caption line) is exported
    assert "参考文献" in document_xml
    # outline levels are real heading structures, and the TOC is a field Word can update
    assert "Heading1" in document_xml or "heading 1" in document_xml.lower()
    reopened = Document(str(target))
    heading_styles = [p.style.name for p in reopened.paragraphs if p.style.name.lower().startswith("heading")]
    assert heading_styles


def test_export_falls_back_to_markdown_and_html(scratch):
    result = export(sample_profile(), scratch / "out", force_fallback=True)
    assert result.fallback is True
    assert result.format == "markdown"
    assert result.error
    assert Path(result.path).exists()
    html_path = Path(result.extra[0])
    assert html_path.exists()
    assert "基于对比学习的短文本分类" in html_path.read_text(encoding="utf-8")


def test_export_fallback_records_the_real_error(scratch, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated renderer failure")

    monkeypatch.setattr(docx_module, "render_docx", boom)
    result = export(sample_profile(), scratch / "out")
    assert result.fallback is True
    assert "simulated renderer failure" in (result.error or "")
    assert (scratch / "out" / "thesis.md").exists()


def test_numbering_finds_broken_references_and_builds_toc():
    profile = sample_profile()
    profile.update_chapter(
        "ch_design",
        "图 1: 方法总览\n\n表 2: 对比结果\n\n表 3 给出了细节。\n\n\\label{fig:overview}\n\n见图 9。",
    )
    report = collect_numbering(profile)
    assert report.toc
    assert any(item.kind == "figure" and item.number == "1" for item in report.items)
    assert any(item.kind == "table" and item.number == "2" for item in report.items)
    problems = {(problem.kind, problem.target) for problem in report.problems}
    # "表 2: 对比结果" is a caption, so table 2 exists; "表 3" and "图 9" have no caption
    assert ("table", "2") not in problems
    assert ("table", "3") in problems
    assert ("figure", "9") in problems
    assert report.ok is False


def test_review_diff_comments_and_suggestions():
    from runtime.thesis.review import (
        ReviewError,
        SupervisoryComment,
        Suggestion,
        apply_suggestion,
        comment_id,
        diff_chapter,
        suggestion_id,
    )

    hunks = diff_chapter("one\ntwo\nthree", "one\nTWO\nthree")
    assert [hunk.op for hunk in hunks] == ["equal", "replace", "equal"]

    comment = SupervisoryComment(comment_id=comment_id("补充实验", "ch_design"), chapter_id="ch_design", body="补充实验")
    assert comment.state == "open"
    comment.resolve("addressed", "在 3.2 节补充")
    assert comment.describe()["state"] == "addressed"
    with pytest.raises(ReviewError):
        comment.resolve("open")
    with pytest.raises(ReviewError):
        SupervisoryComment(comment_id="x", chapter_id="", body="no chapter")

    suggestion = Suggestion(
        suggestion_id=suggestion_id("ch_intro", "方法", "改进方法"), chapter_id="ch_intro", find="方法", replace="改进方法"
    )
    assert apply_suggestion("我们使用该方法", suggestion) == "我们使用该方法".replace("方法", "改进方法", 1)
    with pytest.raises(ReviewError):
        apply_suggestion("完全不同的一段话", suggestion)


def test_integrity_report_flags_untraceable_claims():
    from runtime.thesis.evidence import Claim, EvidenceLedger, Source
    from runtime.thesis.review import integrity_report

    profile = sample_profile()
    ledger = EvidenceLedger()
    ledger.add(Claim(claim_id="clm_1", text="没有来源的断言存在"))
    ledger.add(
        Claim(
            claim_id="clm_2",
            text="模拟结果显示提升三倍",
            simulated=True,
            experiment={"seed": 42, "script": "scripts/simulate.py"},
            sources=[Source(source_id="", kind="dataset", locator="runs/sim.csv")],
        )
    )
    ledger.add(
        Claim(
            claim_id="clm_3",
            text="有来源的断言存在",
            sources=[Source(source_id="", kind="pdf", locator="a.pdf", page=1)],
        )
    )
    report = integrity_report(profile, ledger, bibliography=[])
    counts = report.describe()["counts"]
    assert counts.get("unsupported_claim") == 1
    assert counts.get("no_bibliography") == 1
    assert report.ok is False

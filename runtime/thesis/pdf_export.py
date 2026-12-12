"""RC17: real PDF export for the thesis workspace.

Renders the thesis profile's chapters into a genuine PDF with reportlab. Chinese text is set
in a CID font (``STSong-Light``) so CJK glyphs are embedded without shipping a font file; if
the font cannot be registered the renderer falls back to Helvetica and says so in the result.

The honesty rule matches the docx exporter: a failed render never claims to have produced a
PDF. The caller receives ``format='pdf'`` only when the bytes were really written and hashed.
"""

from __future__ import annotations
import logging
import sys

import hashlib
from pathlib import Path
from typing import Any

from runtime.thesis.docx import ExportResult

PDF_AVAILABLE = True
try:  # pragma: no cover - import failure is environment-specific
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer
except Exception:  # noqa: BLE001 - any import failure means "no pdf support"
    _log.debug("suppressed exception at %s:%d: %s", __name__, 27, sys.exc_info()[1])
    PDF_AVAILABLE = False



_log = logging.getLogger(__name__)
class PdfExportError(RuntimeError):
    """A PDF export that cannot be completed."""


def _register_font() -> str:
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        return "STSong-Light"
    except Exception:  # noqa: BLE001 - fall back to the built-in font
        _log.debug("suppressed exception at %s:%d: %s", __name__, 39, sys.exc_info()[1])
        return "Helvetica"


def _escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_pdf(
    profile: Any,
    target: Path,
    *,
    bibliography: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not PDF_AVAILABLE:
        raise PdfExportError("reportlab is not installed, so a PDF cannot be generated")
    font = _register_font()
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ThesisTitle", parent=styles["Title"], fontName=font, fontSize=20, leading=28
    )
    heading_style = ParagraphStyle(
        "ThesisHeading", parent=styles["Heading1"], fontName=font, fontSize=15, leading=22
    )
    body_style = ParagraphStyle(
        "ThesisBody", parent=styles["BodyText"], fontName=font, fontSize=11, leading=18
    )
    document = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        leftMargin=25 * mm,
        rightMargin=25 * mm,
        topMargin=25 * mm,
        bottomMargin=25 * mm,
        title=str(getattr(profile, "title", "") or ""),
    )
    story: list[Any] = [Paragraph(_escape(profile.title), title_style)]
    subtitle = " · ".join(
        part
        for part in (
            str(getattr(profile, "degree_label", lambda: "")() or ""),
            str(getattr(profile, "discipline", "") or ""),
        )
        if part
    )
    if subtitle:
        story.append(Paragraph(_escape(subtitle), body_style))
    story.append(Spacer(1, 12 * mm))
    chapters = 0
    for chapter in getattr(profile, "chapters", []) or []:
        chapters += 1
        story.append(Paragraph(_escape(chapter.title), heading_style))
        body = (getattr(chapter, "body", "") or "").strip()
        if body:
            for paragraph in body.split("\n\n"):
                cleaned = paragraph.strip()
                if cleaned:
                    story.append(Paragraph(_escape(cleaned).replace("\n", "<br/>"), body_style))
                    story.append(Spacer(1, 4 * mm))
        else:
            story.append(Paragraph("<i>(empty chapter)</i>", body_style))
        story.append(PageBreak())
    records = bibliography or []
    if records:
        story.append(Paragraph("参考文献", heading_style))
        for index, record in enumerate(records, start=1):
            authors = ", ".join(record.get("authors") or [])
            line = (
                f"[{index}] {authors}. {record.get('title', '')}. "
                f"{record.get('venue', '')}, {record.get('year', '')}."
            )
            story.append(Paragraph(_escape(line), body_style))
            story.append(Spacer(1, 3 * mm))
    document.build(story)
    return {"chapters": chapters, "bibliography": len(records), "font": font}


def export_pdf(
    profile: Any,
    out_dir: Path,
    *,
    bibliography: list[dict[str, Any]] | None = None,
    stem: str = "thesis",
) -> ExportResult:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{stem}.pdf"
    report = render_pdf(profile, target, bibliography=bibliography)
    payload = target.read_bytes()
    if not payload.startswith(b"%PDF"):
        target.unlink(missing_ok=True)
        raise PdfExportError("reportlab did not produce a valid PDF header")
    return ExportResult(
        format="pdf",
        path=str(target),
        bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        extra=[
            f"chapters={report['chapters']}",
            f"bibliography={report['bibliography']}",
            f"font={report['font']}",
        ],
    )


__all__ = ["PDF_AVAILABLE", "PdfExportError", "export_pdf", "render_pdf"]

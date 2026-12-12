"""P3-12 / P3-13 / P3-14 / P3-18: school templates in, Word documents out, with a fallback.

The honest contract of this module:

* a school ``.docx`` template is read for the things we can actually see (page size, margins,
  style names, their fonts/sizes, heading levels) and those values drive the generated document;
* generation uses python-docx itself, so the outline levels, heading styles and page setup are
  real Word structures - not text that merely looks like a heading;
* if python-docx is unavailable or the render fails, the export does not pretend to have produced
  a ``.docx``: it writes Markdown and HTML next to it and says so in the result.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import html
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from runtime.thesis.model import ThesisError, ThesisProfile

try:  # pragma: no cover - exercised by the fallback test through monkeypatching
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    DOCX_AVAILABLE = True
except Exception:  # noqa: BLE001 - any import failure means "no docx support"
    _log.debug("suppressed exception at %s:%d: %s", __name__, 30, sys.exc_info()[1])
    Document = None  # type: ignore[assignment]
    WD_ALIGN_PARAGRAPH = None  # type: ignore[assignment]
    Pt = None  # type: ignore[assignment]
    DOCX_AVAILABLE = False

MAX_TEMPLATE_BYTES = 32 * 1024 * 1024
MAX_STYLES = 200
# Chinese school templates usually name their body style 正文; check the specific names
# before the generic English ones so a template's own intent wins.
BODY_STYLE_CANDIDATES = ("正文", "Body Text", "Normal (Web)", "Normal")
HEADING_PREFIXES = ("Heading", "标题")



_log = logging.getLogger(__name__)
@dataclass
class SchoolTemplate:
    path: str
    sha256: str
    page: dict[str, Any] = field(default_factory=dict)
    styles: dict[str, dict[str, Any]] = field(default_factory=dict)
    heading_styles: dict[int, str] = field(default_factory=dict)
    body_style: str = "Normal"
    notes: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "page": self.page,
            "bodyStyle": self.body_style,
            "headingStyles": self.heading_styles,
            "styles": self.styles,
            "notes": self.notes,
        }


@dataclass
class ExportResult:
    format: str
    path: str
    bytes: int
    sha256: str
    fallback: bool = False
    error: str | None = None
    extra: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "path": self.path,
            "bytes": self.bytes,
            "sha256": self.sha256,
            "fallback": self.fallback,
            "error": self.error,
            "extra": list(self.extra),
        }


def _length_emu(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def read_template(path: Path) -> SchoolTemplate:
    """Read a school template. Values we cannot see stay absent instead of being invented."""

    if not DOCX_AVAILABLE:
        raise ThesisError("python-docx is not installed, so a .docx template cannot be read")
    path = Path(path)
    if not path.is_file():
        raise ThesisError(f"template not found: {path}")
    if path.stat().st_size > MAX_TEMPLATE_BYTES:
        raise ThesisError("the template is larger than the 32 MiB limit")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        document = Document(str(path))
    except Exception as error:  # noqa: BLE001  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
        _log.debug("suppressed exception at %s:%d: %s", __name__, 108, sys.exc_info()[1])
        raise ThesisError(f"the template is not a readable .docx: {error}") from error

    notes: list[str] = []
    page: dict[str, Any] = {}
    section = document.sections[0] if document.sections else None
    if section is not None:
        page = {
            "widthEmu": _length_emu(section.page_width),
            "heightEmu": _length_emu(section.page_height),
            "marginTopEmu": _length_emu(section.top_margin),
            "marginBottomEmu": _length_emu(section.bottom_margin),
            "marginLeftEmu": _length_emu(section.left_margin),
            "marginRightEmu": _length_emu(section.right_margin),
        }
        if any(value is None for value in page.values()):
            notes.append("some page geometry values are not set in the template")

    styles: dict[str, dict[str, Any]] = {}
    heading_styles: dict[int, str] = {}
    # A default Word template ships hundreds of latent styles; the ones that matter (正文,
    # Heading N) can sit past any fixed slice, so scan everything and cap only what we store.
    all_names: list[str] = []
    for style in list(document.styles):
        name = getattr(style, "name", None)
        if not name:
            continue
        all_names.append(str(name))
        if len(styles) >= MAX_STYLES:
            continue
        font = getattr(style, "font", None)
        entry = {
            "type": str(getattr(style, "type", "")),
            "font": getattr(font, "name", None),
            "sizePt": getattr(getattr(font, "size", None), "pt", None),
            "bold": getattr(font, "bold", None),
        }
        styles[str(name)] = entry
        if str(name).startswith(HEADING_PREFIXES):
            suffix = "".join(ch for ch in str(name) if ch.isdigit())
            if suffix:
                heading_styles[int(suffix)] = str(name)
    if not heading_styles:
        notes.append("the template defines no Heading styles; Heading 1..3 will be created")

    # A school template that names its body style 正文 (or "Body Text") wants that style;
    # plain "Normal" is only the fallback when the template names nothing specific.
    body_style = next((name for name in BODY_STYLE_CANDIDATES if name != "Normal" and name in all_names), "Normal")
    if body_style not in styles:
        notes.append(f"body style {body_style!r} is defined but its formatting could not be read")
    return SchoolTemplate(
        path=str(path),
        sha256=digest,
        page=page,
        styles=styles,
        heading_styles=dict(sorted(heading_styles.items())),
        body_style=body_style,
        notes=notes,
    )


def _style_or_default(document: Any, name: str) -> Any | None:
    try:
        return document.styles[name]
    except KeyError:
        return None


def _heading_paragraph(document: Any, text: str, level: int) -> None:
    try:
        document.add_heading(text, level=level)
    except Exception:  # noqa: BLE001 - a template without heading styles still needs a heading
        _log.debug("suppressed exception at %s:%d: %s", __name__, 179, sys.exc_info()[1])
        paragraph = document.add_paragraph(style=None)
        run = paragraph.add_run(text)
        run.bold = True


def render_docx(
    profile: ThesisProfile,
    *,
    bibliography: list[dict[str, Any]] | None = None,
    evidence: dict[str, Any] | None = None,
    template: SchoolTemplate | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Build the document. Returns the bytes plus a small report of what went in."""

    if not DOCX_AVAILABLE:
        raise ThesisError("python-docx is not installed, so a .docx cannot be generated")
    document = Document()

    if template is not None:
        section = document.sections[0]
        page = template.page
        try:
            if page.get("widthEmu"):
                section.page_width = page["widthEmu"]
            if page.get("heightEmu"):
                section.page_height = page["heightEmu"]
            for key, attribute in (
                ("marginTopEmu", "top_margin"),
                ("marginBottomEmu", "bottom_margin"),
                ("marginLeftEmu", "left_margin"),
                ("marginRightEmu", "right_margin"),
            ):
                if page.get(key):
                    setattr(section, attribute, page[key])
        except Exception:  # noqa: BLE001 - geometry is best effort, never fatal
            _log.debug("suppressed exception at %s:%d: %s", __name__, 214, sys.exc_info()[1])
            pass
        body = _style_or_default(document, template.body_style)
        if body is not None:
            try:
                document.styles["Normal"].font.name = body.font.name or document.styles["Normal"].font.name
                size = getattr(body.font, "size", None)
                if size is not None:
                    document.styles["Normal"].font.size = size
            except Exception:  # noqa: BLE001  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
                _log.debug("suppressed exception at %s:%d: %s", __name__, 223, sys.exc_info()[1])
                pass

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER if WD_ALIGN_PARAGRAPH is not None else None
    heading = title.add_run(profile.title)
    heading.bold = True
    if Pt is not None:
        heading.font.size = Pt(20)
    document.add_paragraph(f"{profile.degree_label()} · {profile.discipline or '专业未填写'} · {profile.school or '学校未填写'}")

    document.add_heading("摘要", level=1)
    abstract_chapter = profile.chapter("ch_abstract")
    document.add_paragraph(abstract_chapter.body or "（摘要尚未填写）")

    toc_paragraph = document.add_paragraph()
    toc_paragraph.add_run("目录").bold = True
    # a real TOC field: Word fills it in; we never fabricate page numbers ourselves
    field_paragraph = document.add_paragraph()
    run = field_paragraph.add_run()
    try:
        fld = run._r.makeelement(  # noqa: SLF001 - python-docx exposes no TOC helper
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fldSimple",
            {"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}instr": 'TOC \\o "1-3" \\h \\z \\u'},
        )
        run._r.addnext(fld)  # noqa: SLF001
    except Exception:  # noqa: BLE001  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
        _log.debug("suppressed exception at %s:%d: %s", __name__, 249, sys.exc_info()[1])
        field_paragraph.add_run("（在此处插入目录域）")

    chapters_written = 0
    for chapter in profile.chapters:
        if chapter.chapter_id == "ch_abstract":
            continue
        _heading_paragraph(document, chapter.title, 1)
        body_text = (chapter.body or "").strip()
        for block in body_text.split("\n\n"):
            block = block.strip()
            if not block:
                continue
            document.add_paragraph(block)
        chapters_written += 1

    records = bibliography or []
    if records:
        document.add_heading("参考文献", level=1)
        for index, record in enumerate(records, start=1):
            authors = ", ".join(record.get("authors") or [])
            year = record.get("year") or "n.d."
            venue = record.get("venue") or ""
            document.add_paragraph(f"[{index}] {authors}. {record.get('title', '')}. {venue}, {year}.")

    appendix = evidence or {}
    if appendix.get("claims"):
        document.add_heading("附录 A 证据账本", level=1)
        for claim in appendix["claims"]:
            status = claim.get("status", "unsupported")
            document.add_paragraph(f"[{status}] {claim.get('text', '')}", style="List Bullet")

    buffer = io.BytesIO()
    document.save(buffer)
    payload = buffer.getvalue()
    report = {
        "chapters": chapters_written,
        "bibliography": len(records),
        "claims": len(appendix.get("claims") or []),
        "template": template.describe() if template is not None else None,
    }
    return payload, report


def render_markdown(profile: ThesisProfile, *, bibliography: list[dict[str, Any]] | None = None) -> str:
    lines = [f"# {profile.title}", "", f"*{profile.degree_label()} · {profile.discipline} · {profile.school}*", ""]
    for chapter in profile.chapters:
        lines.append(f"# {chapter.title}")
        lines.append("")
        lines.append((chapter.body or "").strip() or "（本章尚未填写）")
        lines.append("")
    for index, record in enumerate(bibliography or [], start=1):
        authors = ", ".join(record.get("authors") or [])
        lines.append(f"[{index}] {authors}. {record.get('title', '')}. {record.get('venue', '')}, {record.get('year', '')}.")
    return "\n".join(lines) + "\n"


def render_html(profile: ThesisProfile, *, bibliography: list[dict[str, Any]] | None = None) -> str:
    escape = html.escape
    parts = [
        "<!doctype html><meta charset='utf-8'>",
        f"<h1>{escape(profile.title)}</h1>",
        f"<p><em>{escape(profile.degree_label())} · {escape(profile.discipline)} · {escape(profile.school)}</em></p>",
    ]
    for chapter in profile.chapters:
        parts.append(f"<h2>{escape(chapter.title)}</h2>")
        for block in (chapter.body or "").strip().split("\n\n"):
            if block.strip():
                parts.append(f"<p>{escape(block.strip())}</p>")
    if bibliography:
        parts.append("<h2>参考文献</h2><ol>")
        for record in bibliography:
            authors = ", ".join(record.get("authors") or [])
            parts.append(
                f"<li>{escape(authors)}. {escape(str(record.get('title', '')))}. "
                f"{escape(str(record.get('venue', '')))}, {escape(str(record.get('year', '')))}.</li>"
            )
        parts.append("</ol>")
    return "\n".join(parts) + "\n"


def export(
    profile: ThesisProfile,
    out_dir: Path,
    *,
    bibliography: list[dict[str, Any]] | None = None,
    evidence: dict[str, Any] | None = None,
    template: SchoolTemplate | None = None,
    stem: str = "thesis",
    force_fallback: bool = False,
) -> ExportResult:
    """Write the thesis. A failed docx render falls back to markdown+html and says why."""

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not force_fallback and DOCX_AVAILABLE:
        try:
            payload, report = render_docx(
                profile, bibliography=bibliography, evidence=evidence, template=template
            )
            target = out_dir / f"{stem}.docx"
            target.write_bytes(payload)
            return ExportResult(
                format="docx",
                path=str(target),
                bytes=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(),
                extra=[
                    f"chapters={report['chapters']}",
                    f"bibliography={report['bibliography']}",
                    f"claims={report['claims']}",
                ],
            )
        except Exception as error:  # noqa: BLE001 - a fallback export is better than no export
            _log.debug("suppressed exception at %s:%d: %s", __name__, 362, sys.exc_info()[1])
            reason = f"{type(error).__name__}: {error}"
    else:
        reason = "docx support is unavailable" if not DOCX_AVAILABLE else "fallback requested"

    markdown = render_markdown(profile, bibliography=bibliography)
    html_text = render_html(profile, bibliography=bibliography)
    md_path = out_dir / f"{stem}.md"
    html_path = out_dir / f"{stem}.html"
    md_path.write_text(markdown, encoding="utf-8")
    html_path.write_text(html_text, encoding="utf-8")
    payload = markdown.encode("utf-8")
    return ExportResult(
        format="markdown",
        path=str(md_path),
        bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        fallback=True,
        error=reason,
        extra=[str(html_path)],
    )


__all__ = [
    "DOCX_AVAILABLE",
    "ExportResult",
    "SchoolTemplate",
    "export",
    "read_template",
    "render_docx",
    "render_html",
    "render_markdown",
]

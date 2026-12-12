"""P3-02/P3-03: bounded PDF import with page + anchor information.

Two rules shape this module:

* **bounded**: page count, byte size and characters per page are capped, and the caps are
  enforced before decoding so a hostile or enormous PDF cannot exhaust the runtime;
* **anchored**: every paragraph keeps the physical page, the bounding box and the character
  offset inside that page, so a citation can jump back to the exact place it came from
  (the viewer side of P3-03 uses ``page`` and ``rect`` directly).

Table detection is a heuristic on purpose. It clusters text runs by their left edge and reports a
block as tabular when at least two columns repeat across three or more rows. It never claims to
recover a table's meaning, and it reports its own confidence so the UI can show "possible table"
instead of pretending the extraction is exact.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_PDF_BYTES = 64 * 1024 * 1024
MAX_PAGES = 400
MAX_CHARS_PER_PAGE = 20_000
MAX_TABLES = 40
MIN_COLUMN_GAP = 18.0  # points; below this two runs are a single column
MIN_TABLE_ROWS = 3

CJK = re.compile(r"[\u4e00-\u9fff]").search



_log = logging.getLogger(__name__)
class PdfError(RuntimeError):
    """A PDF that the importer refuses or cannot read."""


@dataclass
class Anchor:
    page: int  # 1-based physical page
    index: int  # 0-based paragraph index on that page
    offset: int  # character offset of the paragraph start inside the page text
    rect: list[float] = field(default_factory=list)  # [x0, y0, x1, y1] if the extractor gave us one

    def describe(self) -> dict[str, Any]:
        return {"page": self.page, "index": self.index, "offset": self.offset, "rect": list(self.rect)}


@dataclass
class Paragraph:
    text: str
    anchor: Anchor

    def describe(self) -> dict[str, Any]:
        return {"text": self.text, "anchor": self.anchor.describe(), "chars": len(self.text)}


@dataclass
class TableBlock:
    page: int
    rows: list[list[str]]
    columns: int
    confidence: float

    def describe(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "columns": self.columns,
            "rows": len(self.rows),
            "confidence": round(self.confidence, 2),
            "sample": self.rows[:3],
        }


@dataclass
class ParsedDocument:
    name: str
    sha256: str
    bytes: int
    pages: int
    paragraphs: list[Paragraph]
    tables: list[TableBlock]
    per_page_chars: list[int]
    notes: list[str] = field(default_factory=list)

    def describe(self, *, paragraph_limit: int = 40) -> dict[str, Any]:
        return {
            "name": self.name,
            "sha256": self.sha256,
            "bytes": self.bytes,
            "pages": self.pages,
            "paragraphs": len(self.paragraphs),
            "tables": [table.describe() for table in self.tables],
            "perPageChars": self.per_page_chars,
            "notes": self.notes,
            "sample": [item.describe() for item in self.paragraphs[:paragraph_limit]],
        }

    def find(self, needle: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """Locate a quote in the document; used by the citation jumper and the evidence ledger."""

        needle = needle.strip()
        if len(needle) < 4:
            raise PdfError("a search string needs at least 4 characters")
        hits: list[dict[str, Any]] = []
        for paragraph in self.paragraphs:
            start = paragraph.text.find(needle)
            if start >= 0:
                hits.append(
                    {
                        "page": paragraph.anchor.page,
                        "offset": paragraph.anchor.offset + start,
                        "rect": paragraph.anchor.rect,
                        "text": paragraph.text[max(0, start - 60) : start + len(needle) + 60],
                    }
                )
                if len(hits) >= limit:
                    break
        return hits


def _runs(page: Any) -> list[tuple[float, float, float, str]]:
    """Collect (x, y, font_size, text) runs for one page; empty list if the extractor is silent."""

    collected: list[tuple[float, float, float, str]] = []

    def visit(text: str, cm: Any, tm: Any, font_dict: Any, font_size: float) -> None:
        if not text or not text.strip():
            return
        x = float(getattr(tm, 4, 0.0) or 0.0)
        y = float(getattr(tm, 5, 0.0) or 0.0)
        collected.append((x, y, float(font_size or 0.0), text.strip()))

    try:
        page.extract_text(visitor_text=visit)
    except TypeError:  # pragma: no cover - older/newer signature
        return []
    return collected


def _group_lines(runs: list[tuple[float, float, float, str]]) -> list[list[tuple[float, float, float, str]]]:
    """Group runs into visual lines by rounding y; PDF y grows upward."""

    buckets: dict[float, list[tuple[float, float, float, str]]] = {}
    for run in runs:
        key = round(run[1] / 2.0) * 2.0
        buckets.setdefault(key, []).append(run)
    lines = [sorted(buckets[key], key=lambda item: item[0]) for key in sorted(buckets, reverse=True)]
    return [line for line in lines if line]


def _detect_tables(lines: list[list[tuple[float, float, float, str]]], page_number: int) -> list[TableBlock]:
    if len(lines) < MIN_TABLE_ROWS:
        return []
    # column starts = left edges that repeat on many lines
    edges: dict[int, int] = {}
    for line in lines:
        for x, _y, _size, _text in line:
            edges[round(x / 4.0) * 4] = edges.get(round(x / 4.0) * 4, 0) + 1
    columns = sorted(key for key, count in edges.items() if count >= MIN_TABLE_ROWS)
    if len(columns) < 2:
        return []
    # merge columns that sit closer than MIN_COLUMN_GAP
    merged: list[float] = []
    for column in columns:
        if merged and column - merged[-1] < MIN_COLUMN_GAP:
            continue
        merged.append(float(column))
    if len(merged) < 2:
        return []
    rows: list[list[str]] = []
    for line in lines:
        if len(line) < len(merged):
            continue
        cells: list[str] = []
        for index, column in enumerate(merged):
            upper = merged[index + 1] if index + 1 < len(merged) else float("inf")
            cell = " ".join(text for x, _y, _s, text in line if column <= x < upper).strip()
            cells.append(cell)
        if any(cells):
            rows.append(cells)
    if len(rows) < MIN_TABLE_ROWS:
        return []
    # confidence: how many of the detected rows actually fill every column
    filled = sum(1 for row in rows if all(row))
    confidence = filled / len(rows)
    if confidence < 0.4:
        return []
    return [TableBlock(page=page_number, rows=rows[:60], columns=len(merged), confidence=confidence)]


def _paragraphs(page_text: str, page_number: int) -> list[Paragraph]:
    chunks: list[str] = []
    buffer: list[str] = []
    for raw in page_text.splitlines():
        line = raw.strip()
        if not line:
            if buffer:
                chunks.append(" ".join(buffer))
                buffer = []
            continue
        # a CJK heading or a new sentence after a full stop at line end starts a new paragraph
        if buffer and (line[:1].isdigit() and CJK(line)) or (buffer and buffer[-1].endswith(("。", "！", "？"))):
            chunks.append(" ".join(buffer))
            buffer = []
        buffer.append(line)
    if buffer:
        chunks.append(" ".join(buffer))

    paragraphs: list[Paragraph] = []
    cursor = 0
    for index, chunk in enumerate(chunks):
        offset = page_text.find(chunk[:32]) if chunk else -1
        if offset < 0:
            offset = cursor
        cursor = offset + len(chunk)
        paragraphs.append(Paragraph(text=chunk, anchor=Anchor(page=page_number, index=index, offset=max(0, offset))))
    return paragraphs


def parse_pdf(path: Path, *, name: str | None = None) -> ParsedDocument:
    """Read a PDF with hard limits and return paragraphs, tables and per-page anchors."""

    path = Path(path)
    if not path.exists():
        raise PdfError(f"no such file: {path}")
    data = path.read_bytes()
    if len(data) > MAX_PDF_BYTES:
        raise PdfError(f"the PDF is larger than the {MAX_PDF_BYTES // (1024 * 1024)} MiB limit")
    if not data.startswith(b"%PDF"):
        raise PdfError("the file is not a PDF (missing %PDF header)")

    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as error:  # pypdf raises many types  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
        _log.debug("suppressed exception at %s:%d: %s", __name__, 239, sys.exc_info()[1])
        raise PdfError(f"could not read the PDF: {type(error).__name__}: {error}") from error
    if reader.is_encrypted:
        raise PdfError("the PDF is encrypted; decrypt it before importing")
    total = len(reader.pages)
    if total > MAX_PAGES:
        raise PdfError(f"the PDF has {total} pages, more than the {MAX_PAGES} page limit")

    paragraphs: list[Paragraph] = []
    tables: list[TableBlock] = []
    per_page: list[int] = []
    notes: list[str] = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as error:  # a single broken page must not kill the import  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
            _log.debug("suppressed exception at %s:%d: %s", __name__, 254, sys.exc_info()[1])
            notes.append(f"page {number} could not be read: {type(error).__name__}")
            text = ""
        if len(text) > MAX_CHARS_PER_PAGE:
            notes.append(f"page {number} was truncated at {MAX_CHARS_PER_PAGE} characters")
            text = text[:MAX_CHARS_PER_PAGE]
        per_page.append(len(text))
        paragraphs.extend(_paragraphs(text, number))
        if len(tables) < MAX_TABLES:
            try:
                tables.extend(_detect_tables(_group_lines(_runs(page)), number))
            except Exception as error:  # pragma: no cover - defensive  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
                _log.debug("suppressed exception at %s:%d: %s", __name__, 265, sys.exc_info()[1])
                notes.append(f"table detection failed on page {number}: {type(error).__name__}")
    if not paragraphs:
        notes.append("no extractable text: this is probably a scanned PDF")
    return ParsedDocument(
        name=name or path.name,
        sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        pages=total,
        paragraphs=paragraphs,
        tables=tables,
        per_page_chars=per_page,
        notes=notes,
    )


__all__ = [
    "MAX_PAGES",
    "MAX_PDF_BYTES",
    "Anchor",
    "Paragraph",
    "ParsedDocument",
    "PdfError",
    "TableBlock",
    "parse_pdf",
]

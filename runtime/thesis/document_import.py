"""RC13.4: Literature document import and parsing.

Accepts a real uploaded PDF or DOCX file, persists it inside the project workspace, parses
it into metadata + per-page / per-section text, and integrates the result into both the
project's literature collection and (for PDFs) the evidence graph.

Reuse, not reinvention:

* PDF text extraction reuses :mod:`runtime.thesis.pdf` (the RC6.3 parser) so page anchors,
  paragraphs and the printed-page detection stay identical to the evidence extractor.
* DOCX extraction uses ``python-docx`` (already a dependency) for paragraphs and tables.

Honesty rules:

* every extracted ``exact_text`` comes from the real file; nothing is invented.
* physical page number and printed page number are kept distinct; when the printed page
  cannot be determined it is reported as ``unavailable``, never guessed.
* a scanned/image PDF with no extractable text is reported with ``text_available=false``
  and an explicit ``scanned`` marker rather than silently treated as empty prose.
* parsing failures raise :class:`DocumentImportError` with a real reason; the caller records
  the failure state and never stores a fabricated parse.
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



_log = logging.getLogger(__name__)
class DocumentImportError(RuntimeError):
    """A document could not be imported or parsed."""


@dataclass
class DocumentImportResult:
    """The outcome of importing one document into a project."""

    document_id: str
    rel_path: str
    kind: str  # "pdf" | "docx"
    bytes: int
    sha256: str
    title: str
    authors: list[str]
    year: int | None
    page_count: int
    section_count: int
    table_count: int
    text_available: bool
    scanned: bool
    printed_page_available: bool
    abstract: str
    sections: list[dict[str, Any]]
    tables: list[dict[str, Any]]
    references: list[str]
    notes: list[str] = field(default_factory=list)
    collection_item_id: str = ""
    source_id: str = ""

    def describe(self) -> dict[str, Any]:
        return {
            "documentId": self.document_id,
            "relPath": self.rel_path,
            "kind": self.kind,
            "bytes": self.bytes,
            "sha256": self.sha256,
            "title": self.title,
            "authors": list(self.authors),
            "year": self.year,
            "pageCount": self.page_count,
            "sectionCount": self.section_count,
            "tableCount": self.table_count,
            "textAvailable": self.text_available,
            "scanned": self.scanned,
            "printedPageAvailable": self.printed_page_available,
            "abstract": self.abstract,
            "sections": list(self.sections),
            "tables": list(self.tables),
            "references": list(self.references),
            "notes": list(self.notes),
            "collectionItemId": self.collection_item_id,
            "sourceId": self.source_id,
        }


_REF_LINE = re.compile(r"^\s*\[?\d{1,3}[\].]\s+", re.M)
_SECTION_HEADING = re.compile(r"^\s{0,3}(\d+(\.\d+)*\.?\s+[A-Z].{2,60}|[A-Z][A-Za-z ]{2,40})\s*$")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _detect_title(lines: list[str]) -> str:
    for line in lines[:12]:
        stripped = line.strip()
        if len(stripped) >= 8 and not stripped.lower().startswith(("http", "doi", "arxiv")):
            return re.sub(r"\s+", " ", stripped)[:200]
    return ""


def _detect_authors(lines: list[str]) -> list[str]:
    for line in lines[:15]:
        stripped = line.strip()
        if stripped and re.match(r"^[A-Z][A-Za-z.\-'\u4e00-\u9fff ]{2,80}$", stripped) and not stripped.lower().startswith("abstract"):
            parts = [p.strip() for p in stripped.split(",") if p.strip()]
            if 2 <= len(parts) <= 6:
                return parts
    return []


def _detect_year(text: str) -> int | None:
    match = re.search(r"\b(19|20)\d{2}\b", text[:4000])
    return int(match.group(0)) if match else None


def _extract_references(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    references: list[str] = []
    collecting = False
    for line in lines:
        if re.match(r"^\s*(references|bibliography)\s*$", line, re.I):
            collecting = True
            continue
        if collecting:
            if line.endswith((".", ")", ",")) or _REF_LINE.match(line + "\n"):
                references.append(line)
            if len(references) >= 200:
                break
    return references


def _split_sections(pages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Group page text into sections by detected headings; returns sections + notes."""

    sections: list[dict[str, Any]] = []
    notes: list[str] = []
    current = {"title": "Introduction", "pages": [], "text": ""}
    for page in pages:
        for line in page["text"].splitlines():
            match = _SECTION_HEADING.match(line)
            if match and len(line.strip()) < 60:
                heading = line.strip()
                if current["text"] or current["pages"]:
                    sections.append(_finalize_section(current))
                current = {"title": heading, "pages": [page["number"]], "text": ""}
                continue
            current["text"] += line + "\n"
            if page["number"] not in current["pages"]:
                current["pages"].append(page["number"])
    if current["text"] or current["pages"]:
        sections.append(_finalize_section(current))
    return sections, notes


def _finalize_section(section: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": section["title"],
        "pages": list(section["pages"]),
        "charCount": len(section["text"]),
        "preview": re.sub(r"\s+", " ", section["text"])[:160],
    }


class DocumentImportService:
    """Imports and parses uploaded literature documents into a project."""

    def __init__(
        self,
        store: Any,
        *,
        project_root: Any = None,
        evidence_graph: Any = None,
        projects_service: Any = None,
    ) -> None:
        self.store = store
        self.project_root = project_root
        self.graph = evidence_graph
        self.projects = projects_service

    def import_document(
        self,
        project_id: str,
        *,
        kind: str,
        data: bytes,
        filename: str = "",
        doi: str = "",
        url: str = "",
    ) -> DocumentImportResult:
        """Persist, parse and integrate one uploaded document.

        ``kind`` is ``"pdf"`` or ``"docx"``. The file is written into the project workspace,
        its sha256 is computed from the real bytes, and the parse result is integrated into the
        collection and (for PDFs) the evidence graph. Re-importing an identical file (same
        sha256) is idempotent at the document-source level.
        """

        kind = (kind or "").lower()
        if kind not in {"pdf", "docx"}:
            raise DocumentImportError(f"unsupported document kind: {kind}")
        if not data:
            raise DocumentImportError("the uploaded document is empty")

        digest = _sha256(data)
        rel = f"literature/{filename or f'document.{kind}'}"
        root = self._require_root(project_id)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

        pages, tables, notes = self._parse(kind, data)
        page_texts = [page["text"] for page in pages]
        full_text = "\n".join(page_texts)
        lines = [line for line in full_text.splitlines() if line.strip()]
        title = _detect_title(lines)
        authors = _detect_authors(lines)
        year = _detect_year(full_text)
        sections, section_notes = _split_sections(pages)
        notes.extend(section_notes)
        references = _extract_references(full_text)
        text_available = bool(full_text.strip())
        scanned = (not text_available) if kind == "pdf" else False
        printed_page_available = any(page.get("printed") for page in pages)

        document_id = f"doc_{digest[:16]}"
        result = DocumentImportResult(
            document_id=document_id,
            rel_path=rel,
            kind=kind,
            bytes=len(data),
            sha256=digest,
            title=title,
            authors=authors,
            year=year,
            page_count=len(pages),
            section_count=len(sections),
            table_count=len(tables),
            text_available=text_available,
            scanned=scanned,
            printed_page_available=printed_page_available,
            abstract=self._detect_abstract(full_text),
            sections=sections,
            tables=tables,
            references=references,
            notes=notes,
        )

        # Integrate into the project collection (deduplicated by DOI/title).
        if self.projects is not None and title:
            item = self.projects.add_to_collection(
                project_id,
                title=title,
                authors=authors,
                doi=doi,
                year=year,
                url=url or rel,
                source_id=document_id,
                tags=[kind],
                verification_state="unverified",
            )
            result.collection_item_id = item["item_id"]
            self.store.update_collection_metadata(
                project_id,
                item["item_id"],
                abstract=result.abstract,
                citation_count=0,
                literature_type=kind,
                data_source="upload",
                source_trust="repository",
                quality_score=0.5 if text_available else 0.2,
            )

        # Integrate the PDF document into the evidence graph as a real source.
        if self.graph is not None and kind == "pdf":
            try:
                source = self.graph.create_source(
                    project_id,
                    "pdf",
                    title=title or filename,
                    authors=authors,
                    doi=doi,
                    url=url or rel,
                    year=year,
                    doi_verification="unverified",
                    created_by="document-import",
                    extensions={"document_id": document_id, "sha256": digest, "rel_path": rel},
                )
                result.source_id = source["source_id"]
            except Exception as error:  # noqa: BLE001 - collection integration already done
                _log.debug("suppressed exception at %s:%d: %s", __name__, 294, sys.exc_info()[1])
                notes.append(f"evidence graph source creation failed: {error}")

        self.store.audit(
            "literature_document_import",
            {"projectId": project_id, "documentId": document_id, "kind": kind, "sha256": digest},
        )
        return result

    def _require_root(self, project_id: str) -> Path:
        if self.project_root is None:
            raise DocumentImportError("no project root resolver attached to the import service")
        return self.project_root(project_id)

    def _parse(self, kind: str, data: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        if kind == "pdf":
            return self._parse_pdf(data)
        return self._parse_docx(data)

    def _parse_pdf(self, data: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        try:
            from runtime.thesis.pdf_extractor import analyze_document
        except ImportError:  # pragma: no cover
            from .pdf_extractor import analyze_document  # type: ignore
        try:
            pdf_path = _pdf_from_bytes(data)
            analysis = analyze_document(pdf_path)
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
            _log.debug("suppressed exception at %s:%d: %s", __name__, 321, sys.exc_info()[1])
            raise DocumentImportError(f"could not parse PDF: {error}") from error
        pages = [
            {
                "number": page.page_number,
                "text": page.text,
                "printed": page.printed_page_number,
                "scanned": page.scanned,
                "section": page.section_title,
                "notes": list(page.notes),
            }
            for page in analysis.pages
        ]
        tables = [
            {"page": table.page, "rows": len(table.rows), "text": " ".join(cell for row in table.rows for cell in row)}
            for table in analysis.document.tables
        ]
        notes = list(analysis.document.notes)
        for page in analysis.pages:
            notes.extend(page.notes)
        return pages, tables, notes

    def _parse_docx(self, data: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        try:
            from docx import Document
        except ImportError as error:
            raise DocumentImportError("python-docx is required to parse DOCX files") from error
        try:
            document = Document(io.BytesIO(data))
        except Exception as error:  # noqa: BLE001  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
            _log.debug("suppressed exception at %s:%d: %s", __name__, 350, sys.exc_info()[1])
            raise DocumentImportError(f"could not parse DOCX: {error}") from error
        pages = [{"number": 1, "text": "\n".join(p.text for p in document.paragraphs), "printed": None}]
        tables = [
            {"page": 1, "rows": len(table.rows), "text": " ".join(cell.text for row in table.rows for cell in row)}
            for table in document.tables
        ]
        return pages, tables, []

    def _detect_abstract(self, text: str) -> str:
        match = re.search(r"abstract\s*(.+?)(?:\n\s*(?:introduction|keywords|1\s)|\Z)", text[:8000], re.I | re.S)
        if not match:
            return ""
        return re.sub(r"\s+", " ", match.group(1)).strip()[:600]


def _pdf_from_bytes(data: bytes) -> Any:
    """Write the bytes to a temp path so ``parse_pdf`` (which takes a path) can read it."""

    import tempfile

    handle = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    handle.write(data)
    handle.close()
    return Path(handle.name)


__all__ = [
    "DocumentImportError",
    "DocumentImportResult",
    "DocumentImportService",
]

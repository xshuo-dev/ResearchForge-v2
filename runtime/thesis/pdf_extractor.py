"""RC6.3: PDF evidence extraction and grounding to the Evidence Graph.

The pipeline is:

    PDF -> parse_pdf() (reused) -> per-page text / metadata / sections / scan detection
        -> EvidenceExtractor -> exact_text + hash + page/section/paragraph locator
        -> EvidenceGraphService -> Source(pdf) / Evidence / Locator + relations

The two rules that matter for this phase:

* **every evidence fragment is real text taken from a real PDF page** - ``exact_text`` comes
  from ``parse_pdf`` output and is never composed by the model, and ``page_number`` is the
  PDF's physical page, never a guessed or invented page;
* **physical page and printed page are different things** - the physical page is reported as
  ``page_number``; ``printed_page_number`` is only set when a printed page number is actually
  recognised on the page, otherwise it stays ``None`` and is explicitly marked unavailable.

Scanned documents are detected, never assumed to have extractable text, and OCR is recorded
under a distinct ``extraction_method`` so it can never be confused with native text extraction.

This module calls no LLM: it extracts and records what the PDF actually contains.
"""

from __future__ import annotations
import logging
import sys

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from runtime.thesis.evidence import quote_present
from runtime.thesis.evidence_graph import (
    EvidenceGraphError,
    EvidenceGraphService,
    NotFoundError,
)
from runtime.thesis.pdf import ParsedDocument, PdfError, parse_pdf

#: Native text extraction from the PDF's own text layer.
METHOD_NATIVE = "native_text"
#: Machine recognition of an image-only page.
METHOD_OCR = "ocr"

#: Heading patterns: "1.2 Title", "Chapter 3", "Abstract", "Appendix A", roman-numeral sections.
_HEADING_RE = re.compile(
    r"^\s*(?:"
    r"(?:chapter|section|appendix|part|article)\s+[ivxlcdmIVXLCDM0-9]+(?:\.[0-9]+)*|"
    r"[0-9]+(?:\.[0-9]+){0,2}\.?\s+[A-Z\u4e00-\u9fff].{0,60}|"
    r"(?:abstract|introduction|methods?|results?|discussion|conclusions?|references|acknowledg(?:e)?ments?|bibliography)"
    r")\s*:?\s*$",
    re.IGNORECASE,
)

#: A bare short line that looks like a printed page number (e.g. "12", "Page 12", "— 12 —").
_PRINTED_PAGE_RE = re.compile(
    r"^\s*(?:page\s*)?(?P<num>\d{1,4})\s*$", re.IGNORECASE
)



_log = logging.getLogger(__name__)
class EvidenceExtractionError(ValueError):
    """A request the extractor refuses."""


def _normalize(text: str) -> str:
    """Whitespace/punctuation-insensitive form, used only for search and matching."""

    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _text_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


@dataclass
class PageRecord:
    """One physical page of a parsed PDF, with its own page number and text."""

    page_number: int
    text: str
    printed_page_number: int | None = None
    section_title: str = ""
    paragraph_index: int = 0
    scanned: bool = False
    notes: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {
            "pageNumber": self.page_number,
            "printedPageNumber": self.printed_page_number,
            "sectionTitle": self.section_title,
            "paragraphIndex": self.paragraph_index,
            "scanned": self.scanned,
            "chars": len(self.text),
            "notes": list(self.notes),
        }


@dataclass
class DocumentMeta:
    """PDF metadata, reported as retrieved (never invented)."""

    title: str = ""
    author: str = ""
    subject: str = ""
    producer: str = ""
    creator: str = ""
    creation_date: str = ""
    modification_date: str = ""
    pages: int = 0
    sha256: str = ""
    bytes: int = 0

    def describe(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "author": self.author,
            "subject": self.subject,
            "producer": self.producer,
            "creator": self.creator,
            "creationDate": self.creation_date,
            "modificationDate": self.modification_date,
            "pages": self.pages,
            "sha256": self.sha256,
            "bytes": self.bytes,
        }


@dataclass
class EvidenceFragment:
    """One extracted evidence fragment, fully grounded to a page."""

    evidence_id: str
    exact_text: str
    normalized_text: str
    text_hash: str
    page_number: int
    printed_page_number: int | None
    section_title: str
    paragraph_index: int
    extraction_method: str
    source_id: str = ""
    locator_id: str = ""

    def extensions(self) -> dict[str, Any]:
        return {
            "extraction_method": self.extraction_method,
            "printed_page_number": self.printed_page_number,
            "section_title": self.section_title,
            "paragraph_index": self.paragraph_index,
            "normalized_text": self.normalized_text,
            "page_number": self.page_number,
            "text_hash": self.text_hash,
        }

    def describe(self) -> dict[str, Any]:
        return {
            "evidenceId": self.evidence_id,
            "exactText": self.exact_text,
            "normalizedText": self.normalized_text,
            "textHash": self.text_hash,
            "pageNumber": self.page_number,
            "printedPageNumber": self.printed_page_number,
            "sectionTitle": self.section_title,
            "paragraphIndex": self.paragraph_index,
            "extractionMethod": self.extraction_method,
            "sourceId": self.source_id,
            "locatorId": self.locator_id,
        }



class DocumentAnalysis:
    """A parsed PDF re-shaped into per-page records with section and printed-page detection."""

    def __init__(self, document: ParsedDocument, meta: DocumentMeta, pages: list[PageRecord]) -> None:
        self.document = document
        self.meta = meta
        self.pages = pages

    @property
    def scanned(self) -> bool:
        return any(page.scanned for page in self.pages)

    @property
    def text_available(self) -> bool:
        return any(page.text.strip() for page in self.pages)

    def describe(self) -> dict[str, Any]:
        return {
            "meta": self.meta.describe(),
            "pages": [page.describe() for page in self.pages],
            "scanned": self.scanned,
            "textAvailable": self.text_available,
            "notes": list(self.document.notes),
        }


def _read_metadata(document: ParsedDocument, raw: dict[str, Any]) -> DocumentMeta:
    """Report PDF metadata exactly as the file declares it; absent fields stay empty."""

    def pick(*keys: str) -> str:
        for key in keys:
            value = raw.get(key)
            if value:
                return str(value)
        return ""

    return DocumentMeta(
        title=pick("/Title"),
        author=pick("/Author"),
        subject=pick("/Subject"),
        producer=pick("/Producer"),
        creator=pick("/Creator"),
        creation_date=pick("/CreationDate"),
        modification_date=pick("/ModDate"),
        pages=document.pages,
        sha256=document.sha256,
        bytes=document.bytes,
    )


def _detect_section(lines: list[str], current: str) -> str:
    """Track the most recent heading so every later paragraph knows its section."""

    for line in lines:
        if _HEADING_RE.match(line.strip()):
            current = line.strip().rstrip(":").strip()
    return current


def _detect_printed_page(lines: list[str]) -> int | None:
    """Find a printed page number on the page, but only when one is genuinely present.

    We deliberately look for a bare page-number line (a common running header/footer). If the
    page shows no such line we return ``None`` instead of substituting the physical page, so the
    physical and printed numbers are never conflated.
    """

    candidates: list[int] = []
    for line in lines:
        match = _PRINTED_PAGE_RE.match(line.strip())
        if match:
            value = int(match.group("num"))
            if 1 <= value <= 9999:
                candidates.append(value)
    # A single repeated bare number is the strongest signal; multiple distinct ones are noise.
    if len(candidates) == 1:
        return candidates[0]
    if candidates and candidates.count(candidates[0]) == len(candidates):
        return candidates[0]
    return None


def _page_has_image(raw_page: Any) -> bool:
    """Heuristic scanned-page detection: does the page carry image XObjects?"""

    try:
        resources = raw_page.get("/Resources")
        if not resources:
            return False
        xobjects = resources.get("/XObject")
        if not xobjects:
            return False
        # A resource dict with any image subtype indicates a scanned/figure page.
        for entry in xobjects.values():
            try:
                obj = entry.get_object()
                subtype = obj.get("/Subtype")
                if subtype in {"/Image", "Image"}:
                    return True
            except Exception:  # noqa: BLE001 - a broken object just means "not an image"
                _log.debug("suppressed exception at %s:%d: %s", __name__, 273, sys.exc_info()[1])
                continue
    except Exception:  # noqa: BLE001  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
        _log.debug("suppressed exception at %s:%d: %s", __name__, 275, sys.exc_info()[1])
        return False
    return False


def analyze_document(path: Path, *, document: ParsedDocument | None = None) -> DocumentAnalysis:
    """Parse a PDF and build per-page records with sections, printed-page detection and scan flags.

    Reuses ``parse_pdf`` for the bounded decoding, and re-reads each page's text directly from
    ``pypdf`` so that the per-page text used for grounding is authoritative and never depends on
    whether the paragraph segmentation happened to produce a chunk.
    """

    path = Path(path)
    doc = document or parse_pdf(path)

    from pypdf import PdfReader

    reader = PdfReader(str(path))
    raw_meta = dict(reader.metadata) if reader.metadata else {}
    meta = _read_metadata(doc, raw_meta)

    pages: list[PageRecord] = []
    section = ""
    for index, raw_page in enumerate(reader.pages):
        page_number = index + 1
        try:
            page_text = raw_page.extract_text() or ""
        except Exception as error:  # a single broken page must not kill the analysis  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
            _log.debug("suppressed exception at %s:%d: %s", __name__, 303, sys.exc_info()[1])
            page_text = ""
            page_note = f"page {page_number} could not be read: {type(error).__name__}"
        else:
            page_note = ""
        lines = [line.strip() for line in page_text.splitlines() if line.strip()]
        section = _detect_section(lines, section)
        printed = _detect_printed_page(lines)
        scanned = _page_has_image(raw_page)
        note = page_note
        if scanned and not page_text.strip():
            note = (note + "; " if note else "") + "image-only page; no native text extracted"
        pages.append(
            PageRecord(
                page_number=page_number,
                text=page_text,
                printed_page_number=printed,
                section_title=section,
                paragraph_index=len(lines),
                scanned=scanned,
                notes=[note] if note else [],
            )
        )
    return DocumentAnalysis(document=doc, meta=meta, pages=pages)


def extract_evidence(
    analysis: DocumentAnalysis,
    *,
    page_number: int,
    text: str,
    method: str = METHOD_NATIVE,
) -> EvidenceFragment:
    """Build a grounded evidence fragment from real page text.

    ``text`` must be a substring of the page's actual extracted text; this is enforced so a
    caller cannot attach a fabricated string to a page.
    """

    text = (text or "").strip()
    if len(text) < 4:
        raise EvidenceExtractionError("an evidence fragment needs at least 4 characters")
    page = None
    for candidate in analysis.pages:
        if candidate.page_number == page_number:
            page = candidate
            break
    if page is None:
        raise EvidenceExtractionError(f"unknown page {page_number} for this document")
    # Ground the fragment: it must actually appear on the page it claims to be from.
    if not quote_present(page.text, text):
        raise EvidenceExtractionError(
            f"the evidence text is not present on page {page_number}; refusing to attach it"
        )
    evidence_id = "evd_" + _text_hash(text)[:12]
    return EvidenceFragment(
        evidence_id=evidence_id,
        exact_text=text,
        normalized_text=_normalize(text),
        text_hash=_text_hash(text),
        page_number=page_number,
        printed_page_number=page.printed_page_number,
        section_title=page.section_title,
        paragraph_index=page.paragraph_index,
        extraction_method=method,
    )



class PDFEvidenceExtractor:
    """Ground extracted PDF evidence into the Evidence Graph.

    Wires the RC6.3 extraction layer to the RC6.1 graph: it creates (or reuses) a ``pdf`` Source
    keyed by document hash, extracts grounded Evidence, attaches a page Locator, and links
    them transactionally. Re-importing the same document is idempotent - evidence already present
    is not duplicated.
    """

    def __init__(self, graph: EvidenceGraphService, *, project_id: str, created_by: str = "pdf-extractor") -> None:
        self.graph = graph
        self.project_id = project_id
        self.created_by = created_by

    def _find_document_source(self, meta: DocumentMeta) -> dict[str, Any] | None:
        """Find an existing PDF Source for this document, keyed by its real sha256, if any."""

        for source in self.graph.list_sources(self.project_id):
            if source.get("kind") == "pdf" and (source.get("extensions") or {}).get("document_sha256") == meta.sha256:
                return source
        return None

    def _ensure_document_source(self, meta: DocumentMeta, existing: dict[str, Any] | None) -> dict[str, Any]:
        """Return the document's Source, creating it only when it does not yet exist."""

        if existing is not None:
            return existing
        source = self.graph.create_source(
            self.project_id,
            "pdf",
            title=meta.title or "",
            authors=[],
            confidence=0.0,
            source_id="src_pdf_" + meta.sha256[:12],
            created_by=self.created_by,
            extensions={"document_sha256": meta.sha256, "document_bytes": meta.bytes, "pages": meta.pages},
        )
        return source

    def import_evidence(
        self,
        analysis: DocumentAnalysis,
        *,
        page_number: int,
        text: str,
        claim_id: str = "",
        method: str = METHOD_NATIVE,
    ) -> dict[str, Any]:
        """Extract one grounded evidence fragment and persist it with its Source and Locator.

        Returns a description of the created evidence plus its relations. Raises on any
        referential failure so the caller's transaction rolls back.
        """

        # One fragment import is a single transaction: if any write fails, the whole
        # fragment, its source link and its locator link roll back together.
        fragment = extract_evidence(analysis, page_number=page_number, text=text, method=method)
        existing_source = self._find_document_source(analysis.meta)

        # Idempotency: if this exact fragment is already grounded to this source, reuse it
        # rather than duplicating the evidence or re-linking and raising a duplicate error.
        if existing_source is not None and self.graph._conn().execute(
            "SELECT 1 FROM evidence_evidence_source"
            " WHERE project_id=? AND evidence_id=? AND source_id=?",
            (self.project_id, fragment.evidence_id, existing_source["source_id"]),
        ).fetchone():
            evidence = self.graph.get_evidence(self.project_id, fragment.evidence_id)
            return {
                "evidence": evidence,
                "sourceId": existing_source["source_id"],
                "locatorId": "",
                "claimId": claim_id,
                "reused": True,
            }

        with self.graph.transaction():
            source = self._ensure_document_source(analysis.meta, existing_source)
            try:
                evidence = self.graph.create_evidence(
                    self.project_id,
                    fragment.exact_text,
                    evidence_id=fragment.evidence_id,
                    confidence=0.0,
                    created_by=self.created_by,
                    extensions=fragment.extensions(),
                )
            except EvidenceGraphError:
                # Already imported: reuse the existing record rather than duplicating it.
                evidence = self.graph.get_evidence(self.project_id, fragment.evidence_id)

            locator = self.graph.create_locator(
                self.project_id,
                source["source_id"],
                "page",
                page=page_number,
                section=fragment.section_title or "",
                ref=f"p{page_number}",
                locator_id="loc_" + fragment.text_hash[:10] + "_p" + str(page_number),
            )
            self.graph.link_evidence_source(self.project_id, evidence["evidence_id"], source["source_id"])
            self.graph.link_evidence_locator(self.project_id, evidence["evidence_id"], locator["locator_id"])

            if claim_id:
                # Only link a claim when the evidence genuinely appears on the cited page.
                self.graph.link_claim_evidence(self.project_id, claim_id, evidence["evidence_id"], "support")
        return {
            "evidence": evidence,
            "sourceId": source["source_id"],
            "locatorId": locator["locator_id"],
            "claimId": claim_id,
        }


__all__ = [
    "DocumentAnalysis",
    "DocumentMeta",
    "EvidenceExtractionError",
    "EvidenceFragment",
    "METHOD_NATIVE",
    "METHOD_OCR",
    "PageRecord",
    "PDFEvidenceExtractor",
    "analyze_document",
    "extract_evidence",
]

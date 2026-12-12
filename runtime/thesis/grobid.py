"""Optional GROBID integration for structured PDF parsing (RC22, audit LIT-04).

GROBID runs as a separate service (typically ``docker run -p 8070:8070
lfoppiano/grobid``). This client is *opt-in*: it is only used when
``RF_GROBID_URL`` is set, and every failure degrades to the built-in pypdf
extractor instead of blocking the pipeline — the auditor's requirement was an
integration seam, not a hard dependency.

Endpoints used (GROBID REST, all POST multipart):
* ``/api/processHeaderDocument`` — title, authors, DOI, abstract, journal
* ``/api/processFulltextDocument`` — TEI XML of the whole paper

Responses are parsed without an XML library dependency: the fields we need are
extracted with the same small regex helpers the rest of the thesis stack uses.
"""

from __future__ import annotations
import logging
import sys

import os
import re
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any

DEFAULT_TIMEOUT = 60.0
_MAX_PDF_BYTES = 32 * 1024 * 1024

_TAG_RE = re.compile(r"<(title|abstract|persName|publPlace|publisher|date)[^>]*>(.*?)</\1>", re.S)
DOI_RE = re.compile(r"<idno type='DOI'[^>]*>(.*?)</idno>", re.I)
_TEI_TITLE_RE = re.compile(r"<titleStmt>.*?<title[^>]*>(.*?)</title>", re.S)



_log = logging.getLogger(__name__)
class GrobidError(RuntimeError):
    pass


@dataclass(frozen=True)
class GrobidHeader:
    title: str
    doi: str
    abstract: str
    authors: list[str]
    journal: str
    year: str

    def describe(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "doi": self.doi,
            "abstract": self.abstract[:300],
            "authors": self.authors,
            "journal": self.journal,
            "year": self.year,
        }


def available() -> bool:
    return bool(os.environ.get("RF_GROBID_URL", "").strip())


def _xml_text(fragment: str) -> str:
    return re.sub(r"<[^>]+>", "", fragment).strip()


def _parse_tei(tei: str) -> GrobidHeader:
    title_match = _TEI_TITLE_RE.search(tei)
    title = _xml_text(title_match.group(1)) if title_match else ""
    doi_match = DOI_RE.search(tei)
    doi = _xml_text(doi_match.group(1)) if doi_match else ""
    abstract_match = re.search(r"<abstract>(.*?)</abstract>", tei, re.S)
    abstract = _xml_text(abstract_match.group(1)) if abstract_match else ""
    authors = [_xml_text(match.group(2)) for match in _TAG_RE.finditer(tei) if match.group(1) == "persName"]
    authors = [name for name in authors if name]
    journal_match = re.search(r"<monogr>.*?<title[^>]*>(.*?)</title>", tei, re.S)
    journal = _xml_text(journal_match.group(1)) if journal_match else ""
    date_match = re.search(r"<publicationStmt>.*?<date[^>]*>(\d{4})", tei, re.S)
    year = date_match.group(1) if date_match else ""
    return GrobidHeader(
        title=title,
        doi=doi.lower().removeprefix("https://doi.org/"),
        abstract=abstract[:4000],
        authors=authors[:30],
        journal=journal[:200],
        year=year,
    )


def _post_pdf(base_url: str, endpoint: str, pdf_bytes: bytes, *, timeout: float) -> str:
    boundary = f"rfgrobid{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="input"; filename="document.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode("ascii") + pdf_bytes + f"\r\n--{boundary}--\r\n".encode("ascii")
    request = urllib.request.Request(
        base_url.rstrip("/") + endpoint,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - operator-configured host
            return response.read(16 * 1024 * 1024).decode("utf-8", errors="replace")
    except Exception as error:  # noqa: BLE001 - document/format boundary: report the failure, keep the workspace
        _log.debug("suppressed exception at %s:%d: %s", __name__, 105, sys.exc_info()[1])
        raise GrobidError(f"GROBID request failed ({endpoint}): {error}") from error


def parse_header(base_url: str, pdf_bytes: bytes, *, timeout: float = DEFAULT_TIMEOUT) -> GrobidHeader:
    if not pdf_bytes or len(pdf_bytes) > _MAX_PDF_BYTES:
        raise GrobidError("pdf is empty or larger than 32 MiB")
    if not base_url.lower().startswith(("http://", "https://")):
        raise GrobidError("RF_GROBID_URL must be an http(s) URL")
    tei = _post_pdf(base_url, "/api/processHeaderDocument", pdf_bytes, timeout=timeout)
    header = _parse_tei(tei)
    if not header.title:
        raise GrobidError("GROBID returned no title; the PDF may not be a scholarly document")
    return header


def parse_fulltext(base_url: str, pdf_bytes: bytes, *, timeout: float = DEFAULT_TIMEOUT) -> str:
    """Return the TEI XML of the full paper (callers parse sections themselves)."""
    if not pdf_bytes or len(pdf_bytes) > _MAX_PDF_BYTES:
        raise GrobidError("pdf is empty or larger than 32 MiB")
    return _post_pdf(base_url, "/api/processFulltextDocument", pdf_bytes, timeout=timeout)


def parse_header_auto(pdf_bytes: bytes) -> dict[str, Any]:
    """Use GROBID when configured; report ``backend`` so callers show the source."""
    if available():
        try:
            header = parse_header(os.environ["RF_GROBID_URL"].strip(), pdf_bytes)
            return {**header.describe(), "backend": "grobid"}
        except GrobidError as error:
            return {"backend": "grobid-failed", "error": str(error), "title": "", "doi": "", "authors": []}
    return {"backend": "unavailable", "title": "", "doi": "", "authors": []}


__all__ = ["GrobidError", "GrobidHeader", "available", "parse_fulltext", "parse_header", "parse_header_auto"]

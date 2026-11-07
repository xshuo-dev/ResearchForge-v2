"""P3: thesis studio - project model, PDF import, literature, bibliography and evidence."""
from runtime.thesis.bibliography import (
    Record,
    parse as parse_bibliography,
    dump as dump_bibliography,
)
from runtime.thesis.evidence import Claim, EvidenceLedger, Source
from runtime.thesis.literature import Arxiv, Crossref, LiteratureError, OpenAlex, Work, dedup, verify_all
from runtime.thesis.model import DEGREE_LEVELS, ThesisError, ThesisProfile
from runtime.thesis.pdf import ParsedDocument, PdfError, parse_pdf

__all__ = [
    "Arxiv",
    "Claim",
    "Crossref",
    "DEGREE_LEVELS",
    "EvidenceLedger",
    "LiteratureError",
    "OpenAlex",
    "ParsedDocument",
    "PdfError",
    "Record",
    "Source",
    "ThesisError",
    "ThesisProfile",
    "Work",
    "dedup",
    "dump_bibliography",
    "parse_bibliography",
    "parse_pdf",
    "verify_all",
]

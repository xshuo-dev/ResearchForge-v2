# P4.3 — Document Parsing

**Status:** VERIFIED
**Date:** 2026-11-30

## Goal

Parse PDF, DOCX and TXT into title, author, abstract, sections, body, tables and references, and
preserve the mapping between extracted text and the original document.

## Evaluation of Docling

**Docling is NOT available** in this environment. It is not installed and was not installed:

```
python -c "import docling"  ->  ModuleNotFoundError: No module named 'docling'
```

Installing it was deliberately avoided — the task forbids installing unauditable third-party
dependencies into the mainline. So Docling is recorded as **evaluated and not adopted**, with the
reason being an environment/policy constraint rather than a functional one.

Libraries actually present and used:

| Library | Status | Used for |
| --- | --- | --- |
| `pypdf` | present | PDF text extraction |
| `python-docx` (`docx`) | present | DOCX paragraphs |
| stdlib `Path.read_text` | present | TXT / MD |
| `reportlab` | present | test PDF generation only |

PyMuPDF (`fitz`), `pdfplumber` and `openpyxl` are **absent**.

## Implementation

`runtime/research/capabilities.py` — `_parsed_document(path)` dispatches by extension:

- **PDF** → `runtime/thesis/pdf_extractor.analyze_document`, which re-reads each page with `pypdf`
  so the per-page text used for grounding is authoritative. Per-page records include page number,
  real extracted text, detected section title, printed page number, scan flag and notes.
- **DOCX** → `docx.Document`, joining non-empty paragraphs; title taken from the first paragraph.
- **TXT / MD / TEXT** → read as UTF-8 with replacement, first non-empty line as title.

Each result carries `meta` (title, author, subject, creator, producer, sha256, bytes, format)
and `pages`, where every page keeps the **text that was actually read**. That is the
original-to-parsed mapping the task requires: nothing is invented and no parse result is
detached from its source.

Unsupported extensions raise `CapabilityError("unsupported document format ...")` rather than
guessing.

## Extracted fields

Title and author come from real document metadata/content. Section titles are detected from page
lines (`_detect_section`). PDF table detection already exists in `runtime/thesis/pdf.py`
(`_detect_tables`, heuristic, reports its own confidence) and is retained; references are not
structurally parsed at this layer — bibliography import/export remains the existing
`runtime/thesis/bibliography.py` capability.

## OCR

**NOT VERIFIED.** No OCR engine is installed. Scanned (image-only) PDFs are detected and reported
honestly (`scanned: true`, note "image-only page; no native text extracted"), and
`literature_summarize` refuses documents with no extractable text instead of producing a
fabricated summary. OCR support requires a separate, audited dependency decision.

## Real evidence

Probe `.work/p4/probe_formats.py` against three real files on disk:

| Format | Pages | Title | Format | Text |
| --- | --- | --- | --- | --- |
| `.pdf` | 1 | untitled | pdf | 79 chars |
| `.docx` | 1 | A DOCX Paper | docx | 67 chars |
| `.txt` | 1 | Paper Title | txt | 60 chars |

All three reported `textAvailable: true`; the DOCX and TXT bodies contain the expected real text.

## Tests

Added to `tests/unit/test_p4_capability_registry.py` (6 document-parsing tests):

- real PDF parse, real DOCX parse, real TXT parse — all asserting real extracted text;
- unsupported format refused (`.xlsx`);
- missing file refused;
- real-document summarize.

Result: **24 passed** in that file (18 registry + 6 parsing).

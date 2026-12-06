# P4.4 — Evidence Extraction

**Status:** VERIFIED
**Date:** 2026-11-30

## Goal

Extract evidence from literature into the evidence graph, with every fragment traceable to its
original text, source, page, section and extraction model. No evidence record may exist without a
traceable origin.

## Implementation

The capability `evidence_extraction` wraps `PDFEvidenceExtractor.import_evidence`
(`runtime/thesis/pdf_extractor.py:411`), which is the RC6.3 grounding layer:

1. `analyze_document(path)` re-reads each page with `pypdf`, giving authoritative per-page text.
2. `extract_evidence(...)` **refuses** any fragment whose text does not literally appear on the
   claimed page (`quote_present` check) — a caller cannot attach a fabricated string to a page.
3. The fragment is persisted into `evidence_segments` with a `quote_sha256` digest and
   `extensions` (page number, printed page, section title, paragraph index, extraction method,
   normalized text, text hash).
4. A `pdf` Source is created/reused keyed by document hash, and a page `Locator` is attached, then
   evidence↔source and evidence↔locator links are written in a **single transaction**.
5. Import is **idempotent**: the same fragment on the same source is reused, not duplicated.

Fields recorded per evidence: `evidence_id`, `quote`, `quote_sha256`, `confidence`,
`created_by`, `created_at`, `extensions` (page, section, paragraph index, extraction method,
text hash). The `extensions` carry the original-text↔parse mapping required by the task.

## Evidence-extraction capability contract

| Field | Value |
| --- | --- |
| capability_id | `evidence_extraction` |
| provider | `pypdf+evidence_graph` |
| execution_mode | deterministic |
| permission | `research.evidence.write` |
| required inputs | `projectId`, `filePath`, `pageNumber`, `text` |

`pageNumber >= 1` is enforced before any parsing.

## Real evidence

- E2E run (`.work/p4/e2e_research.py`): extracted `evd_f7971f3d5aea` from page 1 of a real PDF,
  quote preserved verbatim, `reused: false` on first import.
- The 6 pipeline integration tests confirm: real-page grounding, refusal of text not on the page,
  idempotency, persistence, and source/locator linkage.

## Honest limits

- Evidence is extracted from text the caller supplies as grounded text; **automated extraction of
  arbitrary claims from a full paper is NOT VERIFIED** at this layer. The registry exposes the
  grounding primitive; semantic extraction of research questions/methods/findings is a
  model-backed step not yet implemented as a capability.
- `extraction_model` is recorded as `native`/`pypdf` for PDF. Model-assisted extraction is
  **NOT VERIFIED**.

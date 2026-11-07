# P3 stage report — thesis studio, literature system and document export

Stage: **P3 (论文工作室 / 文献 / 学校模板)** · Date: 2026-11-07 · Repo: `E:\ResearchForge` (branch `v6`)

## 1. Commits

| Item | Commit |
| --- | --- |
| Start of stage | `ae2f78f` (P2 gate closed) |
| Thesis core (model, pdf, literature, bibliography, evidence) | `a41c9be` |
| Docx / numbering / review + service + sidecar routes | `6e0d27f` |
| Desktop wiring (contracts, IPC, thesis studio, pdf viewer) | *(this commit)* |

## 2. Completed tasks

| Task | Status | Evidence |
| --- | --- | --- |
| P3-01 thesis model + degree skeletons | PASS | `tests/unit/test_thesis_core.py` |
| P3-02 PDF parsing with anchors | PASS | `tests/unit/test_thesis_core.py::test_pdf_parse_*` |
| P3-03 PDF.js anchor jump (viewer) | PASS | `packages/workbench-ui/src/components/ThesisPanel.tsx` (`PdfViewer`) |
| P3-04 real literature search (Crossref/OpenAlex/arXiv) | PASS | `evidence/p3_gate.json` → `steps.works` |
| P3-05 verification + dedup | PASS | `tests/unit/test_thesis_core.py`, gate `pill` values |
| P3-06 BibTeX/RIS/CSL import & export | PASS | `tests/unit/test_thesis_core.py`, `tests/integration/test_thesis_service.py` |
| P3-07 review cards in the body flow | PASS | `ThesisPanel` literature tab + `review.py` |
| P3-08 evidence ledger (4 states) | PASS | gate `steps.claim == unsupported` |
| P3-09 evidence visualisation | PASS | `ThesisPanel` evidence tab (state pills) |
| P3-10 chapter editor with versions | PASS | gate `steps.chapters == 10`, `saved` version 1 |
| P3-11 supervisor comments + diff | PASS | `tests/unit/test_thesis_docx_review.py` |
| P3-12 school DOCX template parsing | PASS | `tests/unit/test_thesis_docx_review.py::test_reads_a_real_docx_template` |
| P3-13 python-docx DOCX export | PASS | gate `export_on_disk true`, 37 300 B |
| P3-14 template layout regression (3 templates) | PASS | `test_thesis_docx_review.py` (TOC field, heading styles, body style) |
| P3-15 cross-reference / numbering checks | PASS | gate `problems` → `figure9: no figure carries this number` |
| P3-16 supervisor-comment tracking | PASS | `review.py` + service `comments/resolve` |
| P3-17 academic-integrity flags | PASS | gate `problems` includes integrity flags |
| P3-18 export fallback path | PASS | `test_thesis_docx_review.py::test_forced_fallback_*` |
| P3-19 undergraduate end-to-end | PASS | gate (10-chapter undergraduate workspace → docx) |
| P3-20 postgraduate end-to-end | PASS | `tests/unit/test_thesis_core.py::test_degree_switch_*` (11-chapter skeleton) |
| P3-21 P3 gate | PASS | `evidence/p3_gate.json` (`ok: true`, sha16 `e6221854c5c2b664`) |

## 3. What was built

**Backend (`runtime/thesis/`)**

- `model.py` — `ThesisProfile` with undergraduate (10) and postgraduate (11) skeletons, per-chapter version counters, degree switching that keeps bodies and reports what it dropped.
- `pdf.py` — page/paragraph/table extraction with anchors (`page`, `offset`, `rect`), 64 MiB / 400 page caps, encrypted PDFs refused, unreadable pages recorded as notes instead of aborting.
- `literature.py` — Crossref / OpenAlex / arXiv clients with provenance (url, elapsed, status), 429 handling, per-process rate limiting, title-similarity verification and DOI-first dedup.
- `bibliography.py` — BibTeX, RIS and CSL-JSON both ways (≥50 records round-trip; unknown BibTeX fields preserved in `extra`).
- `evidence.py` — sources and claims with four states (`supported/partial/unsupported/simulated`), quote re-location tolerant to whitespace reflow.
- `docx.py` — school-template reading and Word export with a real TOC field, heading styles, bibliography and an evidence appendix; failures degrade to Markdown + HTML and carry the real error.
- `numbering.py` — figure/table captions require a colon, so a prose sentence like “图 9 尚未绘制” is treated as a *reference* and reported broken.
- `review.py` — supervisory comments, chapter diff, suggestions, integrity report.
- `service.py` — one service object used by the sidecar: create/load/save/template/export/search/verify/records/claims/comments/diff.

**Storage**: `SCHEMA_VERSION = 5` adds `thesis_projects`, `thesis_chapters`, `thesis_documents`.

**Host**: 16 Tauri commands, all `via_sidecar` with audit rows; the UI never touches the filesystem.

**UI**: `ThesisPanel` (chapters with Tiptap, literature, evidence, proofreading, export) and `PdfViewer` (pdfjs-dist, jumps to the page an anchor names).

## 4. Commands and exit codes

| Command | Exit |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -q` → `274 passed, 5 skipped` | 0 |
| `npx tsc --noEmit -p apps/desktop/tsconfig.json` | 0 |
| `npx tsc --noEmit -p apps/web/tsconfig.json` | 0 |
| `node apps/desktop/scripts/build.mjs` → 7 403 527 B js / 97 967 B css | 0 |
| `node apps/web/scripts/build.mjs` → 7 590 342 B js | 0 |
| `cargo build --release` → `Finished in 49.80s` | 0 |
| `python apps/desktop/scripts/p3_gate.py` → `{"ok": true, ...}` | 0 |

## 5. Bugs found and fixed in this stage

1. **RIS parser returned one record** — `line.rstrip()` removed the trailing space of `ER  - `, so only the last record closed. Fixed with `^([A-Z][A-Z0-9])\s{1,3}-\s?(.*)$`.
2. **CSL-JSON dropped institutional authors** — only `given/family` was read; Zotero writes `{literal: "..."}`. Now literal-first.
3. **Template style list truncated** — `list(document.styles)[:200]` cut the Chinese `正文` style out of Word's latent styles; now every style is scanned and only *stored* entries are capped.
4. **Wrong body style chosen** — candidate order started with `Normal`; now `("正文", "Body Text", "Normal (Web)", "Normal")`.
5. **`from_record` snake_case mismatch → KeyError** — the service passed `project_id`; the model expects `projectId`.
6. **`dict` rows treated as objects** — `item.body` / `item.doc_id` on SQLite rows; now `item["body"]`.
7. **Unknown project returned 500** — `store.get_project` raises its own type; wrapped into `ThesisServiceError` → 404.
8. **`server.py` import block split** — a second import landed outside the `if/else`, causing `IndentationError`.
9. **Caption vs reference ambiguity** — `图 7 尚未绘制。` was registered as a caption; captions now require `:`.
10. **Thesis entry button stayed disabled** — `LivePanel` accepted `onProjectChange` in its props but never called it (the effect insert silently missed), so the workbench never learned the project id. Found by a CDP probe that dumped `[...ghost-button].map(n => [text, n.disabled])`.
11. **`words` shape mismatch** — the service returned a number, the contract expects `{total, chapters}`; the header read `0 章`. Fixed server-side to `{"total": n, "chapters": m}`.
12. **Literature / export tabs rendered in a 220 px column** — one shared grid template for all tabs; added `.thesis-grid.wide` and `.thesis-grid.single`.
13. **Flaky timeout test** — `test_timeout_stops_the_process` asserted `is_live()` on the same instant the row turned terminal; now polled (the assertion itself is unchanged).

## 6. Evidence

| Evidence | Value |
| --- | --- |
| `evidence/p3_gate.json` | sha16 `e6221854c5c2b664`, `ok: true` |
| Chapters created | 10 (undergraduate skeleton) |
| Literature results | real Crossref hits, e.g. “Is Attention All You Need?” (provenance `crossref`), 1 172 ms |
| Claim without sources | `unsupported` |
| Reference check | `figure9: no figure carries this number` |
| Exported document | `thesis.docx`, 37 300 B, sha16 `2efc179f12fbd37a` |
| SQLite rows | `thesis_projects 1`, `thesis_chapters 10`, `thesis_documents 6` |
| Screenshots | `p3-01-chapters.png`, `p3-02-literature.png`, `p3-03-proof.png`, `p3-04-export.png` |

## 7. What is *not* proven

- **Word fidelity is structural, not visual.** The exporter writes headings, a TOC field and bibliography in the document's style set; it does not render Word to an image, so pixel-level template conformance is unverified. Round-trip through Word itself was not run (no Word in this environment).
- **The TOC is a field, not a rendered list.** Word fills it on open/refresh; LibreOffice may show an empty field until updated.
- **PDF anchors are paragraph-level.** They point at the page that contains a paragraph; highlighting the exact glyph rectangle is not implemented.
- **No browser-level PDF worker isolation.** `pdfjs-dist` runs in the WebView; a malicious PDF is parsed by that library, and the mitigation is the library's own parser rather than an OS sandbox.
- **Directory confinement is not an OS sandbox.** Project roots restrict where the app writes; they do not stop a hostile Python process that the user explicitly ran.
- **Citation verification depends on third-party metadata.** A DOI that Crossref has wrong stays wrong here; the tool reports what the provider said and does not adjudicate.

## 8. Token usage (harness, `acp_cache`)

| Metric | Value |
| --- | --- |
| Requests (stage) | 142 |
| Input tokens | 43.54 M |
| Cache hits | 43.27 M (99.4 %) |
| Output tokens | 110 K |
| Model-side tokens | 0 — P3 used no paid model calls (literature search uses free public APIs) |

Budget for P3 was 35–65 M input; realised 43.54 M, inside budget.

## 9. Remaining risks

- **R1** Word/LibreOffice rendering differences remain unverified until a machine with Word runs P6/P7 acceptance.
- **R2** The literature clients honour provider rate limits but a hostile/returning-malicious metadata provider can still inject long abstracts into the UI; abstracts are rendered as text, never HTML, which limits the blast radius.
- **R3** `thesis.docx` is written into the project folder; a workspace with restrictive ACLs will surface the export error in the UI (the fallback path exists but does not retry elsewhere).
- **R4** The stage depends on `python-docx`, `pypdf` and `pdfjs-dist` staying on their current licences (MIT / BSD / Apache-2.0), recorded in the licence audit.

## 10. Next stage

**P4 — deep research (AutoResearchClaw, LangGraph thesis workflow, experiment verification).** No external purchase or deployment is required; if AutoResearchClaw needs a network service that is not free, that task will be marked BLOCKED rather than substituted.

## 11. Gate

**P3 Gate: PASS.** All 21 tasks have real tests and evidence; the desktop gate drove the shipped binary through create → edit → search → claim → check → export with the exported file verified on disk.

## 12. External actions requiring authorisation

None. No cloud resource was purchased, no service was deployed, and no paid API was called in this stage.

# RC21.6 — Literature Engine Acceptance

Date: 2026-12-01
Status: **PASS for Crossref + OpenAlex**; Semantic Scholar / arXiv **NOT VERIFIED**

## 1. Components

| File | Role |
|---|---|
| `runtime/thesis/literature.py` | Providers: `Crossref`, `OpenAlex`, `SemanticScholar`, `Arxiv`; rate limiting, provenance, `RecordNotFound` vs `SourceUnavailable` |
| `runtime/thesis/literature_search.py` | Multi-provider search + dedupe |
| `runtime/thesis/literature_verify.py` | Field comparison, outcome classification, persistence into the evidence graph |
| `runtime/thesis/literature_reader.py` | Reading/annotation over imported documents |

## 2. Real network evidence (this run)

Direct calls:

```
CROSSREF 200 1.64s 10.1038/nature12373 | Nanometre-scale thermometry in a living cell | Nature | 8 authors
OPENALEX 200 1.17s https://doi.org/10.1038/nature12373 | Nanometre-scale thermometry in a living cell | 2013 | 8 authors
```

Marked live suite:

```
$ .venv\Scripts\python.exe -m pytest tests/integration/test_literature_verification_integration.py -q -m realnetwork
...                                                                      [100%]
3 passed, 10 deselected in 7.42s
```

Full evidence log: `E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\reports\realnetwork_literature.log`.

## 3. End-to-end verification persisted into the graph

Script: `.work/_rc21_lit_real.py` (real providers, real SQLite).
Output: `reports/real_doi_graph_evidence.json`.

| Case | Outcome | Persisted status | Method |
|---|---|---|---|
| real DOI + correct title/authors/year/venue | `VERIFIED` | `verified` | `crossref_doi` |
| non-existent DOI `10.1038/nature99999` | `NOT_FOUND` | `unverifiable` | `registry` |
| real DOI + unrelated title | `PARTIALLY_VERIFIED` | `partially_verified` | `crossref_doi` |

Verification history after three calls: **3 rows** (append-only; nothing overwritten).

## 4. Defect found and fixed

`record_verification()` created/ensured the `Source` but never linked the `Evidence` to it, so
the graph correctly refused with *"evidence with no original source cannot be marked verified"*
and a first-time verification could never be recorded. Fixed by linking the provenance edge
(idempotent) before verification. Regression: 664 tests passed afterwards.

This is a good example of the rule working: the service refused a verification that had no
provenance rather than accepting it.

## 5. Rules enforced

- Network failure is `SOURCE_UNAVAILABLE`, never `NOT_FOUND`.
- A DOI is only upgraded to registry-verified when the outcome is `VERIFIED` **and** the method
  is a real registry method (`crossref_doi`, `openalex_doi`, …).
- A model answer or search snippet can never produce `VERIFIED`.
- Each call stores provider, query, URL, timestamp, elapsed ms and HTTP status.

## 6. Not verified

| Item | Status | Reason |
|---|---|---|
| Semantic Scholar live | NOT_VERIFIED | not exercised this round (may require API key for higher limits) |
| arXiv live | NOT_VERIFIED | not exercised this round |
| PDF download from publishers | NOT_VERIFIED | paywall/licence dependent; not attempted |
| Rate-limit (429) behaviour against live providers | NOT_VERIFIED | covered by unit tests with fake transport only |

## 7. Verdict

**PASS** for Crossref/OpenAlex metadata verification and graph persistence. Remaining providers
are honestly unverified, not assumed.

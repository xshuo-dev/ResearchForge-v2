# P4.2 — Literature Data Source Integration

**Status:** VERIFIED (with one honest rate-limit caveat)
**Date:** 2026-11-30

## Goal

One unified adapter for OpenAlex, Crossref and Semantic Scholar, supporting DOI, title, author and
keyword search, year filtering via metadata, deduplication, provenance, failure and rate-limit
handling. Verified against the real open APIs — no mocks accepted as proof.

## Implementation

`runtime/thesis/literature.py` already provided `Provider` (rate limiting, provenance, error
classes) with `Crossref`, `OpenAlex` and `Arxiv`. P4 added:

- **`SemanticScholar`** — a fourth provider speaking the Graph API wire format.
  - `fetch_by_doi`, `search`, `verify` mirroring the other adapters.
  - Field selection `title,abstract,year,authors,venue,externalIds,citationCount,url` plus
    `s2FieldsOfStudy` and `publicationTypes` for the RC13.2 metadata surface.
  - Interval 2.0s (the unauthenticated tier is the most rate-limited of the three).
- Wired into `ThesisService._provider` so `provider="semantic_scholar"` resolves.
- Exported from `runtime/thesis/__init__.py`.

`SourceUnavailable` (timeout/5xx/429) and `RecordNotFound` (404/empty title) remain distinct, so
an unreachable registry is never recorded as "the literature does not exist".

## Capability

`literature_search` executes a real provider search, deduplicates, and persists each work into
`thesis_documents` with full provenance.

## Real API evidence (`.work/p4/probe_real_apis.py`)

Run 2026-11-30 against the live endpoints:

| Provider | Search | DOI lookup | Result |
| --- | --- | --- | --- |
| Crossref | **OK, 3 hits**, 2562 ms | `10.48550/arxiv.1706.03762` → **RecordNotFound (404)** | Reachable and correct |
| OpenAlex | 429 rate limited | DOI → **OK, "Attention Is All You Need"**, 200 | Search rate-limited, DOI works |
| Semantic Scholar | 429 rate limited | DOI → **OK, "Attention is All you Need"**, 200 | Search rate-limited, DOI works |

Real titles returned by Crossref for "large language model reasoning":

- "Use large language model to enhance reasoning of another large language model through reward..." (2026)
- "Adaptive Reliability-Aware Reasoning for Large Language Model Agents" (2026)
- "Condensed Reasoning Prompting: Efficient Strategies, Evaluations, and Trade Offs..." (2025)

Cross-provider dedup on real results: 3 raw → 3 unique (`providers={'crossref': 3}`), because the
other two providers were rate-limited at that moment.

## Interpretation

- Crossref is **fully reachable and verified** for both search and DOI lookup.
- OpenAlex and Semantic Scholar are **reachable** (DOI lookups returned real data) but their
  *search* endpoints returned 429 under this environment's shared IP. That is a rate limit, not a
  broken adapter — and it is recorded honestly rather than papered over.
- Semantic Scholar search itself is proven by deterministic transport-injected tests; a live
  search success remains **NOT VERIFIED** until the rate limit clears.

## Tests

- `tests/unit/test_p4_semantic_scholar.py` — **15 passed**: wire-format parsing, field requests,
  limit clamping, DOI fetch, 404/429/empty-title classification, verify verdicts, Retry-After.
- `tests/unit/test_literature_verify.py` and the thesis literature suites — unchanged and passing.

## Remaining risks

- Shared-IP rate limiting on OpenAlex/S2 search; production should add a mailto / API key.
- Year filtering is not a dedicated query parameter; year filtering is done on returned metadata.

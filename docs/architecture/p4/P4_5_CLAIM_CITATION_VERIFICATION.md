# P4.5 — Claim and Citation Verification

**Status:** VERIFIED
**Date:** 2026-11-30

## Goal

Complete the existing verification services so claims and citations are checked against real
evidence and real registries, and record honest results when external services are unavailable.

## Claim verification

Wrapped capability: **`claim_verification`** → `ClaimVerificationService.verify`
(`runtime/thesis/claim_verifier.py:556`).

The four required statuses are all produced by the existing rule analyzer:

| Status | Meaning |
| --- | --- |
| `SUPPORTS` | the evidence directly supports the claim |
| `PARTIALLY_SUPPORTS` | related, but the claim's specific assertions are not confirmed |
| `CONTRADICTS` | the evidence contradicts the claim |
| `INSUFFICIENT` | the evidence does not address the claim |

Each verdict records `result`, `reason`, `components`, `limitations`, `evidence_quote`,
`rule_version` and `source` (rule vs model), and is persisted as an **append-only**
`claim_verifications` row — repeated verifications accumulate rather than overwrite.

The capability serializes the typed `ClaimVerdict` to a JSON-safe record so the registry result
is directly displayable.

## Citation verification

Wrapped capability: **`citation_verification`** → `LiteratureVerifier.verify`
(`runtime/thesis/literature_verify.py:373`).

Checked fields: **DOI, title, authors, year, venue** (the "source" is the provider registry
response). Each call:

- queries the real registries with `fetch_by_doi`;
- records per-provider `ProviderOutcome` (provider, ok, error, error_kind, provenance, raw
  registered metadata);
- compares claimed vs registered fields and reports matched and mismatched fields;
- classifies the aggregate outcome (verified / partially_verified / conflict / unverified).

No DOI supplied is reported **unverifiable** with the reason "no DOI was supplied, so a registry
cannot be queried precisely" — never assumed to be fine.

## Real evidence

E2E run (`.work/p4/e2e_research.py`) on topic *transformer attention mechanism for machine
translation*:

- **Claim** "Transformer attention is the only mechanism connecting the encoder and decoder."
  → verdict `PARTIALLY_SUPPORTS`, reason "the evidence is related to the claim but the claim's
  specific assertions are not confirmed by it (topical coverage 0.43)".
- **Citation** DOI `10.48550/arxiv.1706.03762`, title "Attention Is All You Need",
  authors ["Ashish Vaswani"], year 2017, venue "arXiv" → outcome `PARTIALLY_VERIFIED`,
  reason "the record exists but these fields did not match: venue".
  - Providers reached: `openalex`, `semantic_scholar`.
  - Provider failed: `crossref` with error_kind `record_not_found` (Crossref does not hold the
    arXiv DOI). This is reported as a real finding, not silently ignored.

## Handling unavailability

When a provider is rate-limited or unreachable, the outcome is recorded as unverified/partially
verified with the provider's `error_kind` preserved. Nothing is fabricated. Where a registry simply
does not hold a record, that is a real, reportable fact.

## Tests

- `tests/unit/test_claim_verifier.py`, `tests/unit/test_literature_verify.py` — existing, passing.
- `tests/integration/test_p4_research_pipeline.py` — **6 passed**, including a real verdict being
  persisted into `claim_verifications` and a missing-claim refusal.

## Honest limits

- Claim verification uses the **rule** analyzer by default. The `ModelClaimAnalyzer` exists
  (`runtime/thesis/claim_verifier.py:429`) but model-backed claim analysis is **NOT VERIFIED**
  with a real model key.
- Citation verification depends on live registry reachability; results vary with rate limits, as
  the E2E run demonstrates.

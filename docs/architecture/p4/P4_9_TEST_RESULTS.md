# P4.9 — Test Results

**Status:** VERIFIED
**Date:** 2026-11-30
**Environment:** `E:\ResearchForge`, `.venv\Scripts\python.exe`, Windows, PowerShell

## Commands used

```
$env:TEMP='E:\ResearchForge\.work\p4\tmp'; $env:TMP='E:\ResearchForge\.work\p4\tmp'
.\.venv\Scripts\python.exe -m pytest <targets> -p no:cacheprovider -p no:tmpdir -q
```

## New P4 test files

| File | Tests | Result |
| --- | --- | --- |
| `tests/unit/test_p4_capability_registry.py` | 24 | **24 passed** |
| `tests/unit/test_p4_semantic_scholar.py` | 15 | **15 passed** |
| `tests/integration/test_p4_capability_routes.py` | 9 | **9 passed** |
| `tests/integration/test_p4_research_pipeline.py` | 6 | **6 passed** |

**New P4 tests total: 54 — all passing.**

## Coverage by requirement

- **Registry declaration** — all 8 capabilities registered; all 11 required fields populated;
  camelCase `describe()`; duplicate / blank-id refusal; unknown-capability refusal.
- **Validation** — required kwargs, `limit:limit=50` rule, camelCase→snake_case dispatch.
- **Execution** — wall-clock timeout enforced, executor errors re-wrapped, `CapabilityError`
  passes through, thread named after the capability.
- **Document parsing (P4.3)** — real PDF, DOCX and TXT parsing with real extracted text;
  unsupported format and missing file refused; real-document summarize.
- **Semantic Scholar (P4.2)** — wire-format parsing, field requests, limit clamping, DOI fetch,
  404/429/empty-title classification, verify verdicts, Retry-After propagation.
- **Routes (P4.1)** — list / get / execute over the real `Sidecar.handle` dispatch; 404 for
  unknown capability; 400 for missing kwarg, unknown project and non-object body.
- **Pipeline (P4.4/P4.5)** — evidence grounded in real page text, refusal of ungrounded text,
  idempotent re-import, real verdict persisted to `claim_verifications`, missing-claim refusal,
  extraction→verification chain.
- **Python analysis** — real bounded script, non-zero exit, timeout, empty-code refusal.

## Full regression

### Unit suite (all of `tests/unit`)

```
519 passed, 1 skipped in 139.40s
```

Baseline before P4 was **513 passed, 1 skipped**; P4 added 6 more unit tests (the registry file
grew from 18 to 24 after the P4.3 parsing additions). Net **+6 unit tests, no regressions**.

### P4-related integration

```
tests/integration/test_p4_capability_routes.py
tests/integration/test_p4_research_pipeline.py
tests/integration/test_research_workflow_integration.py
tests/integration/test_rc12_project_management_integration.py
=> 36 passed in 11.51s
```

### Research-adjacent integration (literature / evidence / claims / PDF)

```
tests/integration/test_p4_capability_routes.py
tests/integration/test_literature_verification_integration.py
tests/integration/test_pdf_evidence_extraction.py
tests/integration/test_evidence_graph_integration.py
tests/integration/test_claim_verification_integration.py
tests/integration/test_research_workflow_integration.py
=> 73 passed in 59.80s
```

## Static checks

- Python: all modules import and execute; probes ran real code paths.
- TypeScript (`tsc --noEmit`, web + desktop): all P4-added/modified files **clean**.
  Remaining 3 errors are in the user's pre-existing uncommitted `Models.tsx` edit (lines 61, 120,
  134) — **not introduced by P4**.

## Real-network tests

| Test | Status |
| --- | --- |
| Crossref search | **PASS** — 3 real hits |
| Crossref DOI lookup | **PASS** (correctly reports 404 for an arXiv DOI it does not hold) |
| OpenAlex DOI lookup | **PASS** — real record returned |
| Semantic Scholar DOI lookup | **PASS** — real record returned |
| OpenAlex search | **NOT VERIFIED** — 429 rate limited |
| Semantic Scholar search | **NOT VERIFIED** — 429 rate limited |
| Model-backed `paper_generation` | **NOT VERIFIED** — no authorized key in this environment |
| OCR / scanned PDF | **NOT VERIFIED** — no OCR engine available |

## Failure classification

No P4 test failed. The only non-passing items are the external rate limits and missing model
credentials listed above, which are environment constraints and are recorded honestly rather than
forced to pass.

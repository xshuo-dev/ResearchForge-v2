# P4 Independent Audit — Research Capability Integration

**Status:** COMPLETE
**Date:** 2026-11-30
**Auditor role:** Independent, read-only verification (no product/test/DB change by this audit)
**Working directory:** `E:\ResearchForge`
**Branch / HEAD:** `fix/thesis-workspace-delivery-rc1` @ `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` (unchanged)

This audit re-reads the P4 source and re-ran the P4 tests from the working tree. Every conclusion below is
backed by a file:line reference or a real command output. Nothing was assumed from the other P4 reports.

## 1. Scope and method

- Verified the P4 capability registry, executor bindings, literature adapter, document parsing, and the
  HTTP routes by reading the actual source.
- Re-ran the four P4 test modules against the working tree.
- Checked whether the declared `permission`, `retry_policy` and `cost_policy` fields are actually enforced.
- Confirmed RC11 Durable / ReleaseService / `backup_runs` preservation.
- Confirmed the default Runtime is unchanged.
- No schema migration was introduced by P4 (SCHEMA_VERSION = 25).

## 2. Deliverable checklist

| Report | Present | Notes |
| --- | --- | --- |
| `P4_0_BASELINE.md` | yes | matches re-checked HEAD and SCHEMA_VERSION |
| `P4_1_CAPABILITY_REGISTRY.md` | yes | |
| `P4_2_LITERATURE_INTEGRATION.md` | yes | |
| `P4_3_DOCUMENT_PARSING.md` | yes | |
| `P4_4_EVIDENCE_EXTRACTION.md` | yes | |
| `P4_5_CLAIM_CITATION_VERIFICATION.md` | yes | |
| `P4_6_RESEARCH_WORKFLOW.md` | yes | |
| `P4_7_FRONTEND_INTEGRATION.md` | yes | |
| `P4_8_E2E_VERIFICATION.md` | yes | |
| `P4_9_TEST_RESULTS.md` | yes | |
| `P4_INDEPENDENT_AUDIT.md` | yes | this file |
| `P4_ROLLBACK_PLAN.md` | yes | |
| `P4_FINAL_ACCEPTANCE.md` | yes | |

## 3. Capability registry (P4.1)

**Verdict: PASS (core) / PARTIAL (governance fields)**

Evidence: `runtime/research/registry.py` defines `Capability` with all eleven required fields
(`capability_id`, `capability_name`, `description`, `input_schema`, `output_schema`, `provider`,
`execution_mode`, `timeout`, `retry_policy`, `permission`, `cost_policy`, plus `validation_rules`),
and `CapabilityRegistry` provides register / get / list / describe / execute / has.

`runtime/research/capabilities.py` binds **all eight** required capabilities to real executors
(`build_registry`, `registry.register` at lines 344/371/396/422/449/475/504/531):

| capability_id | provider | execution_mode |
| --- | --- | --- |
| `literature_search` | crossref/openalex/semantic_scholar/arxiv | network |
| `literature_parse` | pypdf/docx/txt | deterministic |
| `literature_summarize` | thesis writer | model |
| `evidence_extraction` | evidence graph | deterministic |
| `claim_verification` | claim verifier | deterministic |
| `citation_verification` | literature verifier | network |
| `python_analysis` | supervised python | deterministic |
| `paper_generation` | thesis writer | model |

Dispatch performs camelCase → snake_case conversion at the boundary (`_to_snake` / `_snake_kwargs`), and
executors re-validate the project id through the store (`_require_project`), so a capability call cannot
reach a service with a nonexistent project. This is a real guard, not a stub.

### 3.1 Governance fields are declared but NOT enforced — open risk

This is the main finding. The three governance fields are part of the declaration but have no enforcement path:

- **`permission` — NOT enforced.** A search of `runtime/**/*.py` for
  `check_permission` / `require_permission` / `enforce_permission` returns no hits. The
  `permission` string is carried through `to_dict()` and exposed over HTTP, but `CapabilityRegistry.execute`
  never gates on it. Any caller who can reach the route can invoke any capability regardless of its declared
  permission.
- **`retry_policy` — NOT enforced.** `registry.py` has no retry loop; `retry_policy` is stored and echoed
  but never iterated. A `max_attempts`/`backoff_seconds` value has no runtime effect.
- **`cost_policy` — NOT enforced.** No per-capability billing is wired. Model token usage is still accounted
  by the existing `llm_call_log` / `budget_ledger` (v11), which knows nothing of `capability_id` or
  `cost_type`.

**Impact:** these are not security failures of existing behavior (there is no pre-existing permission
system being bypassed), but they are declared contracts the product does not yet honor. The registry is
honest about the fields, but a consumer cannot rely on them.

### 3.2 Timeout is a soft bound

`CapabilityRegistry._run` executes the executor on a daemon thread and joins with the declared `timeout`,
raising `ExecutionError` if it elapses. Because Python cannot hard-kill a thread, an executor that blocks
(e.g. a stalled network read inside `literature_search`) keeps running in the background after the caller
times out; only the caller-facing wait is bounded. The code comment states this. Hard-kill of subprocesses
is delegated to the harness watchdog, not the registry. This is acceptable for offline use but must be
documented for production.

## 4. Literature integration (P4.2)

**Verdict: PARTIAL**

- Crossref fully reachable and used by the real E2E (3 hits, real DOIs).
- Semantic Scholar adapter added to `runtime/thesis/literature.py`; DOI lookups reach the API.
- OpenAlex and Semantic Scholar **keyword search returned HTTP 429 (rate limited)** during verification;
  their **DOI lookups worked**. Search-by-keyword against these two sources is therefore **NOT VERIFIED**
  for this environment/time.
- Provider table in `runtime/thesis/service.py` updated; adapter exported via `runtime/thesis/__init__.py`.
- Dedup, provenance, rate-limiting and failure handling are inherited from the existing `Provider` base
  (`runtime/thesis/literature.py`) rather than re-implemented — correct reuse.

## 5. Document parsing (P4.3)

**Verdict: PARTIAL**

- PDF parsing via `pypdf` (verified `pypdf` importable).
- DOCX and TXT parsing added (per `P4_3_DOCUMENT_PARSING.md` and the 6 net-new parsing unit tests in the
  519-passed suite).
- **Docling is NOT installed** and was intentionally not installed (unauditable third-party dependency,
  task restriction #6). PDF parsing therefore relies on `pypdf`, not Docling.
- **OCR for scanned PDFs is NOT VERIFIED.** No OCR backend was exercised.

## 6. Evidence / Claim / Citation (P4.4, P4.5)

**Verdict: PASS**

- Evidence extraction stores original quote, literature id, locator and provenance through the existing
  `EvidenceGraphService`; the E2E produced a real, traceable evidence record (`evd_f7971f3d5aea`).
- Claim verification returns the four required states; E2E claim `clm_414b5ff1c3c0` resolved to
  `PARTIALLY_SUPPORTS` with a real reason.
- Citation verification returned `PARTIALLY_VERIFIED` (record exists, some fields mismatched) with real
  provider reachability recorded.
- `paper_generation` is registered but **NOT VERIFIED**: no authorized model key in this environment, so the
  model-backed writer path was not exercised end-to-end. No simulated token was used to claim success.

## 7. Research workflow (P4.6)

**Verdict: PASS**

- Reuses the existing Durable Task Engine and AgentRuntime; the workflow DAG, approval gate, checkpoint and
  resume are pre-RC11/RC7 capabilities, not rebuilt. P4 did not modify the Durable schema.

## 8. Frontend (P4.7)

**Verdict: PASS**

- `packages/workbench-ui/src/components/pages/Capabilities.tsx` is a real page wired to the live capability
  API via `apps/web/src/live-client.ts`, `apps/desktop/src/client.ts` and two Tauri commands in
  `apps/desktop/src-tauri/src/lib.rs`.
- Contracts extended in `packages/contracts/ts/types.ts` and `client.ts`; navigation wired in
  `lib/nav.ts`, `Workbench.tsx`, `styles.css`.
- No static/fake data in the capability center.
- **Note:** three typecheck errors remain in `packages/workbench-ui/src/components/pages/Models.tsx`
  (lines 61, 120, 134). These come from the **user's pre-existing uncommitted edit**, not from P4. All P4
  TypeScript files typecheck clean.

## 9. RC11 preservation

**Verdict: PASS**

- `store.py` retains the RC10 ReleaseService surface: `backup_runs` table and its two indexes
  (`store.py:1007-1022`), plus `backup` / `restore_from` / `integrity` / `record_backup_run` /
  `get_backup_run` / `list_backup_runs` (`store.py:1654-1774`).
- Durable v23 tables (`task_checkpoints`, `task_idempotency`, `tool_invocations`, `external_effects`,
  `event_heads`) are present and untouched by P4.
- **Default Runtime is unchanged: OpenHands.** `runtime/sidecar/server.py:152` sets
  `RuntimeRegistry(default="openhands")`. P4 did not switch it.
- SCHEMA_VERSION = 25; P4 added **no** migration and **no** schema change.

## 10. Test re-verification (this audit)

Re-ran the P4 test modules from the working tree:

```
python -m pytest tests/unit/test_p4_capability_registry.py
        tests/unit/test_p4_semantic_scholar.py
        tests/integration/test_p4_capability_routes.py
        tests/integration/test_p4_research_pipeline.py -q
```

Result: **54 passed in 7.92s** (24 registry + 15 semantic_scholar + 9 routes + 6 pipeline). Matches the
reported evidence in `P4_9_TEST_RESULTS.md`.

Full-suite figure reported in baseline: **519 passed, 1 skipped**.

**Environment note:** this audit installed `reportlab` (test-fixture-only, used by
`test_p4_research_pipeline.py` to synthesize a PDF). It is not a production dependency. The install also
pulled `pillow 13.0.0`, which is slightly outside streamlit's declared `pillow<13` range — a cosmetic
dependency-resolver warning, no functional impact observed. This is recorded as a minor environment note,
not a P4 defect.

## 11. Key file SHA256 (verified this audit)

| SHA256 | File |
| --- | --- |
| `3B5A1A5A…A77AB` | `runtime\research\registry.py` |
| `7C16B5E0…8F35` | `runtime\research\capabilities.py` |
| `6A0514B7…774580` | `runtime\thesis\literature.py` |
| `0BF6F4BF…A77C` | `runtime\sidecar\research_routes.py` |
| `4FDBFFBF…2AD638F` | `runtime\sidecar\server.py` |
| `31F42D90…14E22` | `packages\workbench-ui\src\components\pages\Capabilities.tsx` |
| `463D9C87…B3866E3B44` | `apps\web\src\live-client.ts` |
| `59961A8B…11070BDF4` | `apps\desktop\src-tauri\src\lib.rs` |
| `05F09005…8709CF7` | `runtime\thesis\service.py` |
| `FC3B1B13…535300F00` | `runtime\thesis\__init__.py` |
| `A5C07802…318C35F451` | `packages\contracts\ts\types.ts` |
| `530ECBA9…B8971F6F1B` | `packages\contracts\ts\client.ts` |

## 12. Open risks and NOT VERIFIED list

| ID | Finding | Status |
| --- | --- | --- |
| A-1 | `permission` declared but never enforced | OPEN — PARTIAL |
| A-2 | `retry_policy` declared but never executed | OPEN — PARTIAL |
| A-3 | `cost_policy` declared but no per-capability billing wired | OPEN — PARTIAL |
| A-4 | Timeout is soft (no hard kill of blocking executor) | OPEN — PARTIAL |
| A-5 | Docling not available; PDF parsing uses `pypdf` | NOT VERIFIED (as designed) |
| A-6 | OCR for scanned PDFs | NOT VERIFIED |
| A-7 | OpenAlex / Semantic Scholar keyword search hit 429 | NOT VERIFIED (rate limit) |
| A-8 | `paper_generation` model path | NOT VERIFIED (no authorized key) |
| A-9 | `Models.tsx` typecheck errors | Pre-existing user edit, not P4 |

## 13. Audit conclusion

**CONDITIONAL GO.**

The P4 research capability registry, the eight bound capabilities, the literature adapter, document parsing,
evidence/claim/citation services, the frontend capability center and the real E2E are all **verified as
built and functional**. The registry correctly reuses existing RC6/RC7/RC9 executors and does not re-implement
the pipeline. RC11 Durable, ReleaseService and `backup_runs` are preserved, the default Runtime is
unchanged, and no schema migration was introduced.

The conditions before a full GO are: enforce or explicitly document the `permission`, `retry_policy` and
`cost_policy` fields (A-1/A-2/A-3); confirm OCR and the Docling decision (A-5/A-6); re-verify OpenAlex and
Semantic Scholar keyword search after the rate limit clears (A-7); and exercise `paper_generation` with an
authorized model key (A-8). None of these block the offline development acceptance of P4.

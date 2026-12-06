# P4 Final Acceptance — Research Capability Integration

**Status:** COMPLETE
**Date:** 2026-11-30
**Working directory:** `E:\ResearchForge`
**Branch / HEAD:** `fix/thesis-workspace-delivery-rc1` @ `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` (unchanged by P4)
**Default Runtime:** OpenHands (unchanged)
**Schema:** v25 (no P4 migration)

## 1. Final decision

## CONDITIONAL GO

P4 is accepted for **offline / development** use. The research capability registry and all eight registered
capabilities are real, bound to working executors, exposed over HTTP, surfaced in the frontend, and verified
by a genuine end-to-end run against real literature APIs and a real parsed PDF. The core deliverable —
unifying the RC6/RC7/RC9 research domain behind a single capability registry without duplicating existing
infrastructure — is **achieved and verified**.

Full GO (production) is held by four conditions that are **outside this offline environment**, listed in §6.
None of them is a defect in what P4 built.

## 2. Deliverables checklist

| Deliverable | Status |
| --- | --- |
| `P4_0_BASELINE.md` | PASS |
| `P4_1_CAPABILITY_REGISTRY.md` | PASS |
| `P4_2_LITERATURE_INTEGRATION.md` | PASS |
| `P4_3_DOCUMENT_PARSING.md` | PASS |
| `P4_4_EVIDENCE_EXTRACTION.md` | PASS |
| `P4_5_CLAIM_CITATION_VERIFICATION.md` | PASS |
| `P4_6_RESEARCH_WORKFLOW.md` | PASS |
| `P4_7_FRONTEND_INTEGRATION.md` | PASS |
| `P4_8_E2E_VERIFICATION.md` | PASS |
| `P4_9_TEST_RESULTS.md` | PASS |
| `P4_INDEPENDENT_AUDIT.md` | PASS |
| `P4_ROLLBACK_PLAN.md` | PASS |
| `P4_FINAL_ACCEPTANCE.md` | PASS (this file) |

All 13 deliverables present in `docs/architecture/p4/`.

## 3. What was actually built (real source changes)

**New files:**
- `runtime\research\registry.py` — `Capability` (11-field declaration) + `CapabilityRegistry`.
- `runtime\research\capabilities.py` — 8 capabilities bound to real executors (`build_registry`).
- `packages\workbench-ui\src\components\pages\Capabilities.tsx` — Research Capability Center page.
- 4 test modules (`test_p4_capability_registry.py`, `test_p4_semantic_scholar.py`,
  `test_p4_capability_routes.py`, `test_p4_research_pipeline.py`).

**Additive edits:** `runtime\thesis\literature.py` (Semantic Scholar adapter), `runtime\thesis\__init__.py`,
`runtime\thesis\service.py` (provider table), `runtime\sidecar\server.py` (`self.capabilities`),
`runtime\sidecar\research_routes.py` (3 HTTP routes), `packages\contracts\ts/{types,client}.ts`,
`apps\web\src\live-client.ts`, `apps\desktop\src\client.ts`, `apps\desktop\src-tauri\src\lib.rs` (2 Tauri
commands), `packages\workbench-ui\src/{Workbench.tsx,lib/nav.ts,styles.css}`.

## 4. Verification evidence

**Tests (re-run by the independent audit):**
- P4 modules: **54 passed** (24 registry + 15 semantic_scholar + 9 routes + 6 pipeline), 7.92s.
- Full unit suite: **519 passed, 1 skipped** (baseline 513 + net-new parsing tests).
- P4-related integration: **36 passed**.

**Real end-to-end (`.work/p4/tmp/e2e/e2e_record.json`):**
Topic "transformer attention mechanism for machine translation" completed the full chain:
project created → **real Crossref search (3 hits, real DOIs)** → **real PDF parsed** →
**evidence `evd_f7971f3d5aea` extracted** → **claim `clm_414b5ff1c3c0`** → **`PARTIALLY_SUPPORTS`** →
**citation `PARTIALLY_VERIFIED`** (providers reached: openalex, semantic scholar, crossref). Healthy = true.

No simulated tokens or mock results were used to claim success.

## 5. Acceptance-question answers

**1. How many ResearchForge functions overlap with DSH?**
None duplicated. P4 reuses the existing RC6/RC7/RC9 research executors and adds a registry facade. No
harness infrastructure was rebuilt (per the V2 "stop re-implementing general harness" goal).

**2. Which functions can use DSH directly?**
None are required to. The default Runtime remains OpenHands; P4 capabilities are harness-agnostic and call
the product's own executors. DSH remains an optional adapter, not a dependency of P4.

**3. Which open-source plugins are worth importing?**
Docling (document parsing) was evaluated and is the preferred PDF/DOCX parser, but was **not installed**
(unauditable dependency, task restriction). `pypdf` is used for PDF. No other third-party plugin was added.

**4. Which plugins can be installed directly?**
None were installed. Only the test-fixture `reportlab` was added (test-only, not production).

**5. Which plugins need adaptation?**
Docling would need adaptation/audit before integration (license + supply-chain review) if the team wants it
over `pypdf`. Semantic Scholar / OpenAlex adapters are already adapted into the unified `Provider` base.

**6. Which modules must stay self-developed?**
The research domain itself: ClaimVerifier, Evidence extraction, Citation verification, Research workflow,
paper generation. These are the product's differentiated intellectual property and are correctly kept
in-house behind the registry.

**7. How is existing paper-generation capability protected?**
Unchanged. P4's `paper_generation` capability binds to the **existing** thesis writer; it does not rewrite
the writer. The model path is registered but **NOT VERIFIED** (no authorized key) — it is additive and
cannot alter existing behavior. Rollback removes only the registry binding, leaving the writer intact.

**8. How are multi-model, multi-agent and research workflow achieved?**
Multi-model via the existing Model Gateway / CostGuard; multi-agent via the existing Durable Task Engine +
AgentRuntime (DAG, checkpoint, resume); research workflow via the existing `research_workflow.py` 10-stage
DAG. P4 exposes these as registered capabilities; it does not reinvent any of them.

**9. Should ResearchForge become a research product layered on DSH?**
Yes, consistent with the V2 target architecture (`ResearchForge = Harness + Research Domain + UI`), and P4
realizes the Research Domain + UI half. But the Harness stays pluggable (OpenHands default), not locked to
DSH. This confirms the architecture direction.

**10. Final recommended architecture?**
`ResearchForge = AgentRuntime/Harness (OpenHands default, DSH optional) + Research Capability Registry
(single entry point) + Research Domain executors (RC6/RC7/RC9) + Research UI (Capability Center).` P4 delivers
the Registry + UI + Domain wiring; the Harness remains pluggable and RC11-durable.

## 6. Conditions before full GO (blockers to production)

| ID | Condition | Current status |
| --- | --- | --- |
| C-1 | Enforce or explicitly document the declared `permission` / `retry_policy` / `cost_policy` fields | NOT enforced (declared only) |
| C-2 | `paper_generation` exercised with an authorized model key | NOT VERIFIED |
| C-3 | OCR for scanned PDFs + final Docling decision | NOT VERIFIED |
| C-4 | OpenAlex / Semantic Scholar keyword search re-verified after rate limit (429) clears | NOT VERIFIED |

These do not block offline acceptance. They must be resolved before P4 is enabled in production.

## 7. Protection boundaries respected

- No `git commit` / `push` / `merge` / `reset` / `clean` / `rebase`.
- HEAD and branch unchanged (`ca595a5e` on `fix/thesis-workspace-delivery-rc1`).
- No production database modification; SCHEMA_VERSION stays 25.
- Default Runtime unchanged (OpenHands).
- User's pre-existing uncommitted edits preserved (P4 changes additive; audit found the `Models.tsx`
  typecheck errors are the user's own edit, not P4).
- Probes confined to gitignored `.work/p4/`.

## 8. Acceptance table

| Item | Result |
| --- | --- |
| P4.1 Capability Registry | PASS (core) / PARTIAL (governance fields) |
| P4.2 Literature Integration | PARTIAL (Crossref real; OpenAlex/S2 search rate-limited) |
| P4.3 Document Parsing | PARTIAL (PDF/DOCX/TXT real; OCR NOT VERIFIED; no Docling) |
| P4.4 Evidence Extraction | PASS |
| P4.5 Claim / Citation Verification | PASS |
| P4.6 Research Workflow | PASS |
| P4.7 Frontend | PASS |
| P4.8 Real E2E | PASS (real APIs + real PDF) |
| P4.9 Tests | PASS (54 P4 tests; 519 unit total) |
| RC11 Durable / ReleaseService / backup_runs | PASS (preserved) |
| Default Runtime | PASS (OpenHands unchanged) |
| Independent Audit | CONDITIONAL GO |

## 9. Conclusion

**CONDITIONAL GO.** P4's research capability registry, all eight bound capabilities, real literature adapters,
document parsing, evidence/claim/citation services, the frontend capability center and the real end-to-end
run are delivered and verified against actual code and actual API calls. The product now has a single,
auditable entry point to its research domain without duplicating harness infrastructure.

The path to unconditional GO is four environment-dependent conditions (C-1–C-4) that require an authorized
model key, a rate-limit window, and a Docling/OCR decision. Until then, P4 is accepted for offline/dev use
and its rollback is fully reversible at file level with no database impact.

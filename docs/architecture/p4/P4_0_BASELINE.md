# P4.0 — Baseline Verification

**Status:** VERIFIED
**Date:** 2026-11-30
**Working directory:** `E:\ResearchForge`

This report records the actual state of the mainline workspace before P4 development. Every
fact below was read from source or from a real execution, not from assumption.

## 1. Git baseline

| Item | Value | Evidence |
| --- | --- | --- |
| Branch | `fix/thesis-workspace-delivery-rc1` | `git branch --show-current` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` | `git rev-parse HEAD` |
| Commits created during P4 | 0 | no `git commit` was run |
| Push / merge / reset / clean | none | none were run |

The working tree carried pre-existing uncommitted modifications from the user (for example
`packages/workbench-ui/src/components/pages/Models.tsx`, `runtime/sidecar/store.py`,
`runtime/thesis/literature.py`, `runtime/research/budget.py`). P4 did not overwrite any of them;
changes were made additively inside the same files where overlap was unavoidable.

## 2. Schema version

`SCHEMA_VERSION = 25` (`runtime/sidecar/store.py:78`).

The handoff note said v24; the real current value is **v25**. The handoff was stale, and this
report corrects it. Migrations present in `MIGRATIONS`: 1 through 25.

**No schema change was made by P4.** All 13 reports below concern capability registration,
literature adapters and frontend wiring, which reuse existing tables (`project_collection_items`,
`evidence_*`, `workflow_*`, `dag_*`, `budget_*`). No `v26` migration was added.

## 3. Durable Task Engine (RC11) — intact

Verified present and unchanged by P4:

- `task_checkpoints`, `task_idempotency`, `tool_invocations`, `external_effects`, `event_heads`
  (v23) — Durable task state machine.
- `backup_runs` (v22) — ReleaseService backup records.
- Fencing token / lease enforcement in `runtime/sidecar/store.py`.
- `Store.migrate()` / rollback path intact (`store.py:1355-1400`).

P4 does not touch this layer.

## 4. AgentRuntime and Runtime Adapter

- `runtime/harness/runtime_adapter.py` — AgentRuntime contract.
- `runtime/adapters/openhands/agent_runtime.py` — default runtime.
- `runtime/adapters/dsh/` — DSH ACP adapter (offline contract only, per RC11.2).
- **Default runtime is unchanged: OpenHands.** P4 does not switch it.

## 5. Model Gateway

- `runtime/harness/agent_runner.py` with injected `CostGuard` (`runtime/costguard/`) and
  `RequestAuditor`; `ResourceBudget` in `runtime/research/budget.py`.
- Token accounting persists to `llm_call_log` / `budget_ledger` (v11).
- P4 does not modify provider configuration or keys.

## 6. Existing research capability inventory (pre-P4)

RC6/RC7/RC9 had already built most of the research domain. P4's job is to unify and fill gaps,
not to rewrite.

| Layer | Module | What it already provides |
| --- | --- | --- |
| Literature | `runtime/thesis/literature.py` | `Provider` base, `Crossref`, `OpenAlex`, `Arxiv`, `Work`, `dedup`, `verify_all`, rate limiting, provenance |
| Citation | `runtime/thesis/literature_verify.py` | `LiteratureVerifier`, field comparison, outcome classification |
| Evidence | `runtime/thesis/evidence_graph.py` | `EvidenceGraphService` — claims, sources, evidence, locators, citations, verifications |
| Claim | `runtime/thesis/claim_verifier.py` | `analyze_claim_evidence`, `ClaimVerificationService`, 4-state verdicts |
| PDF | `runtime/thesis/pdf.py`, `pdf_extractor.py` | `parse_pdf`, `analyze_document`, `PDFEvidenceExtractor`, grounding |
| Workflow | `runtime/thesis/research_workflow.py` | 10-stage DAG, approval gate, resume/retry |
| Workflow runner | `runtime/research/runner.py` | `start_workflow` / `resume_workflow`, supervised commands |
| Projects | `runtime/thesis/project_manager.py` | RC9 project management, phases, milestones, budget |
| Review/Quality | `review_engine.py`, `quality_evaluator.py`, `paper_reviser.py` | RC6.5/6.6/RC8 |
| Thesis | `service.py`, `docx.py`, `writing.py`, `bibliography.py` | writing, export, records |

## 7. Routes and frontend inventory

- Routes: `runtime/sidecar/server.py` (`/v1/thesis*`, `/v1/research/*`),
  `runtime/sidecar/research_routes.py`.
- Frontend pages (all real, wired to `LiveClient`): Literature, Evidence, PdfReader, Research,
  Review, Workflows, Thesis, Writing, Knowledge, Projects, Conversation, Models, Runtime, Usage.

## 8. Gaps found before P4 work

| Gap | Impact |
| --- | --- |
| No unified capability registry | capability metadata scattered; no single description surface |
| No Semantic Scholar adapter | only 3 of 4 requested literature sources |
| No capability HTTP routes | no programmatic entry to research services |
| No DOCX / TXT parsing | PDF-only document parsing |
| No capability center UI page | no surface to list/execute capabilities |

## 9. P4 changes made (summary)

New files: `runtime/research/registry.py`, `runtime/research/capabilities.py`,
`packages/workbench-ui/src/components/pages/Capabilities.tsx`, 4 test files.

Modified files (additive): `runtime/thesis/literature.py` (SemanticScholar),
`runtime/thesis/__init__.py`, `runtime/thesis/service.py`, `runtime/sidecar/server.py`,
`runtime/sidecar/research_routes.py`, `packages/contracts/ts/types.ts`,
`packages/contracts/ts/client.ts`, `apps/web/src/live-client.ts`,
`apps/desktop/src/client.ts`, `apps/desktop/src-tauri/src/lib.rs`,
`packages/workbench-ui/src/Workbench.tsx`, `packages/workbench-ui/src/lib/nav.ts`,
`packages/workbench-ui/src/styles.css`.

## 10. Verification of the baseline

- Full unit suite after P4: **519 passed, 1 skipped** (includes 39 new P4 tests).
- P4-related integration: **36 passed**.
- Frontend typecheck: my files clean; 3 pre-existing errors remain in the user's uncommitted
  `Models.tsx` edit (lines 61, 120, 134) — not introduced by P4.

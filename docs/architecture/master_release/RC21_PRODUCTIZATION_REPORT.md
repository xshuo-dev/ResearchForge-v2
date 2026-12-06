# RC21 — Productization Report

Date: 2026-12-01
Status: **PASS for RC21.1/21.2/21.3/21.6/21.7/21.9/21.10; PARTIAL for 21.4/21.5/21.8**

## 1. RC21.1 — Missing workbench surfaces

Four surfaces named in the independent audit did not exist. They now do, wired to real APIs.

### 1.1 New backend routes (evidence graph)

`runtime/sidecar/server.py` (thesis handler):

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/v1/thesis/{p}/graph/claims` | list / create claims |
| GET | `/v1/thesis/{p}/graph/claims/{id}` | claim detail |
| GET | `/v1/thesis/{p}/graph/claims/{id}/graph` | claim → evidence → sources → locators |
| GET | `/v1/thesis/{p}/graph/claims/{id}/trace` | full provenance chain |
| POST | `/v1/thesis/{p}/graph/claims/{id}/evidence` | link claim ↔ evidence (support type) |
| GET/POST | `/v1/thesis/{p}/graph/sources` | list / create sources (DOI dedupe) |
| GET | `/v1/thesis/{p}/graph/sources/{id}/evidence` | reverse lookup |
| GET/POST | `/v1/thesis/{p}/graph/evidence` | list / create evidence |
| POST | `/v1/thesis/{p}/graph/evidence/{id}/sources` | link evidence → source |
| POST | `/v1/thesis/{p}/graph/evidence/{id}/verify` | record verification (invariants enforced) |
| GET | `/v1/thesis/{p}/graph/verifications` | append-only history |

Tests: `tests/integration/test_rc21_evidence_graph_api.py` — **10 passed** (including duplicate
relation refusal, unknown IDs, and `verified` refused without proof).

### 1.2 New pages

| Page | Route | Real data |
|---|---|---|
| 证据图谱 | `/evidence-graph` | claims, claim graph, trace, sources, locators |
| 质量门禁 | `/quality-gate` | run gate, verdict, reasons, history |
| 多 Agent 审稿 | `/collaboration` | run review, task table, findings, history |
| 科研闭环 | `/research-loop` | start/resume loop, 8-step table, progress |

All four implement loading, error, empty and live-guard states, and call the host client (no
static fixtures). Nav entries and router entries added.

## 2. RC21.2 — Frontend quality

- `Models.tsx`: replaced the `as never` function lookup (TS2349 at two call sites) with a typed
  `ProviderApi` map; removed the unused `providerReady` (TS6133). No `any`, no strictness change.
- `apps/web` `tsc --noEmit`: **clean**.
- `apps/desktop` `tsc --noEmit`: **clean**.
- Web bundle: **build ok — app.js 7,929,111 bytes; app.css 150,852 bytes**.
- Build pipeline fix: `scripts/build.mjs` did not transform workspace TS outside `apps/web`,
  so `packages/workbench-ui/src/index.ts` reached Rollup untransformed. Added an explicit
  `include` list. This was a pre-existing build break, not caused by RC21.

## 3. RC21.3 — RBAC

Schema v33 + `runtime/security/rbac.py` + server guard. Details and 10 tests in
`RBAC_SECURITY_REPORT.md`.

## 4. RC21.4 / RC21.5 — Boundaries

Python execution: **PARTIAL** (see `PYTHON_EXECUTION_SECURITY_REPORT.md`).
Model gateway: **PARTIAL / NOT VERIFIED** (see `MODEL_GATEWAY_ACCEPTANCE.md`).

## 5. RC21.6 — Literature

Real Crossref/OpenAlex verification persisted into the graph; fixed a real provenance-linking
defect. See `LITERATURE_ENGINE_ACCEPTANCE.md`.

## 6. RC21.9 / RC21.10

Full regression and install/upgrade/rollback are recorded in `FULL_REGRESSION_REPORT.md` and
`INSTALL_UPGRADE_ROLLBACK_REPORT.md`.

## 7. Changed files (this task)

Backend:
`runtime/sidecar/server.py`, `runtime/sidecar/store.py`, `runtime/security/rbac.py` (new),
`runtime/thesis/literature_verify.py`.

Contracts/clients:
`packages/contracts/ts/types.ts`, `packages/contracts/ts/client.ts`,
`apps/web/src/live-client.ts`, `apps/desktop/src/client.ts`.

UI:
`packages/workbench-ui/src/components/pages/{EvidenceGraph,QualityGate,Collaboration,ResearchLoop,Models}.tsx`,
`packages/workbench-ui/src/Workbench.tsx`, `packages/workbench-ui/src/lib/nav.ts`,
`apps/web/scripts/build.mjs`.

Tests:
`tests/integration/test_rc21_evidence_graph_api.py`,
`tests/integration/test_rc21_rbac.py`,
`tests/integration/test_rc21_python_execution_boundary.py`,
`tests/integration/test_rc21_migration_v33.py`.

Docs: this directory.

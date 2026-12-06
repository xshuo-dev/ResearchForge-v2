# ResearchForge — Master Development Baseline

Status: authoritative, updated 2026-12-01 (RF-MASTER-BASELINE-01, RC21 in progress).
Supersedes ad-hoc stage notes for development governance. Historical stage reports stay
valid as history; this file governs what happens next.

## 1. Product

ResearchForge is an **Independent Research Core**: a research agent platform that owns the
research project, its literature, evidence, design, experiments, thesis and delivery.

Target loop:

```
natural language topic → research project → literature → evidence graph → research design
→ data analysis → thesis → claim/citation verification → quality gate → DOCX/PDF delivery
```

It is not a chat wrapper and not a DSH plugin. External harnesses and model providers are
replaceable; project data, research state and artifacts must survive any of them changing.

## 2. Repository baseline

| Item | Value |
|---|---|
| Release line | `E:\ResearchForge` (**only** release candidate) |
| Historical line | `E:\ResearchForge-V2-SideLine` (V2 P3/P4 experiment, recovery object) |
| Branch | `fix/thesis-workspace-delivery-rc1` (both) |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| RC1 ancestor | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457` (verified ancestor) |
| Schema | **33** (v1..v33 continuous; v33 = RC21.3 RBAC) |
| Working tree | 25.98 GB / 368k files, 237 uncommitted entries (all preserved) |

Backup: `E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\` (verified in
`BACKUP_AND_RECOVERY_REPORT.md`).

## 3. Actual stack

| Layer | Implementation |
|---|---|
| Backend | Python 3.12 (`E:\ResearchForge\.venv`), stdlib `http.server` sidecar, loopback + per-launch token |
| Storage | SQLite (`rf.db`), `schema_migrations` table, one transaction per migration version |
| Runtime | `AgentRuntime` abstraction; OpenHands adapter is the default; Native runtime retained; DSH ACP is a target, not verified |
| Durable engine | tasks/runs/events, checkpoints, idempotency keys, lease/fencing, effect reconciliation (v23) |
| Model gateway | provider registry (deepseek/openai/qwen/glm/anthropic/gemini), CostGuard, RequestAuditor, token accounting |
| Research core | `runtime/thesis/*`: evidence graph, literature, verification, PDF extraction, claim verifier, design, analysis, writing, quality, collaboration, research loop |
| Frontend | `packages/workbench-ui` (React) shared by `apps/web` and `apps/desktop` (Tauri) |
| Contracts | `packages/contracts/ts` + `packages/contracts/python/rf_contracts` |

## 4. Capability map (verified this round)

| Capability | Module | State |
|---|---|---|
| Project management (RC9/RC12) | `runtime/thesis/project_manager.py` | IMPLEMENTED |
| Durable task engine (RC11.4) | `runtime/sidecar/store.py`, supervisor | IMPLEMENTED, tests pass |
| Literature search (RC13) | `literature.py`, `literature_search.py` | IMPLEMENTED; Crossref/OpenAlex live-verified |
| Evidence graph (RC6.1/RC14) | `evidence_graph.py` | IMPLEMENTED, 1,258 LOC, HTTP routes added in RC21.1 |
| Literature verification (RC6.2) | `literature_verify.py` | IMPLEMENTED; live VERIFIED/NOT_FOUND/PARTIAL recorded |
| PDF extraction (RC6.3) | `pdf_extractor.py`, `pdf.py` | IMPLEMENTED (native text); OCR PARTIAL |
| Claim verification (RC6.4) | `claim_verifier.py` | Deterministic rules PASS; real-model verdict NOT VERIFIED |
| Study design (RC15) | `study_design.py` | IMPLEMENTED |
| Data analysis (RC16) | `data_analysis.py` | IMPLEMENTED; subprocess isolation only (no OS sandbox) |
| Thesis writing/export (RC17) | `service.py`, `docx.py`, `pdf_export.py` | IMPLEMENTED |
| Quality gate (RC18) | `quality_gate.py`, `quality_evaluator.py` | IMPLEMENTED |
| Multi-agent review (RC19) | `collaboration.py`, `review_engine.py` | IMPLEMENTED |
| Research loop (RC20) | `research_loop.py` | IMPLEMENTED |
| Project RBAC (RC21.3) | `runtime/security/rbac.py`, schema v33 | IMPLEMENTED this round |

## 5. Security boundaries (as measured, not as hoped)

- Sidecar binds loopback and requires `X-RF-Token`; browser origins are rejected.
- Identity is `X-RF-User`; absent header = local launch owner (admin). Unknown principal → 403.
- Project access is deny-by-default with viewer/editor/owner hierarchy; refusals are audited.
- Python analysis runs in a subprocess with `-I`, scrubbed env (KEY/TOKEN/SECRET/PASSWORD/
  CREDENTIAL removed) and a timeout. **It is not an OS sandbox**: filesystem writes outside the
  run directory and outbound network are possible. Recorded in
  `PYTHON_EXECUTION_SECURITY_REPORT.md`.
- Model calls are budget-gated by CostGuard; no paid call is made without authorization.

## 6. Test and acceptance rules

- Every stage records: changed files, commands, raw results, and a PASS/PARTIAL/NOT VERIFIED/
  BLOCKED/FAIL matrix.
- Unit, integration, real-network and real-model results are reported **separately**.
- Mocks may test wiring; they may never be reported as real execution.
- A failing test is never fixed by deleting it, loosening an assertion, or skipping it.
- Historical test numbers are reference only; each acceptance run re-measures.

## 7. Release rules

- No commit, push, PR merge, tag or deployment without explicit approval.
- Schema changes are additive and transactional; production databases are never migrated here.
- Backup verification precedes source modification.
- `NOT VERIFIED` is never written as `PASS`.

## 8. Prohibitions

`reset --hard`, `clean`, `checkout -- .`, `restore .`, `stash`, `rebase`, whole-tree merges
between the two repositories, deleting user files, printing or committing secrets, and paid
model calls without authorization.

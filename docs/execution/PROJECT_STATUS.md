# Project status — ResearchForge v6

Updated: 2026-11-11 (after the release-readiness remediation A-G)

## Where we are

| Stage | State | Evidence |
|---|---|---|
| P0-A environment + dependency audit | PASS (v5, `d989977`) | `docs/P0_environment.md`, `docs/P0_dependency_audit.md` |
| P0-B real OpenHands execution | PASS with one blocked case (v5) | `docs/P0_real_execution.md`, `docs/P0_ACCEPTANCE.md` |
| P0-C workbench foundation (v6) | PASS (gate 10/10, 12 screenshots) | `docs/execution/STAGE_REPORT_P0C.md`, `evidence/p0c_v6_gate.json` |
| P0-D model diag / cancel truth / licence / pricing | PASS (8/8 after revision 2; P0D-02 re-verified with a real agent turn in P1) | `docs/execution/STAGE_REPORT_P0D.md`, `docs/execution/GATE0.md`, [ADR 0003](docs/adr/0003-proprietary-transitive-dependency.md) |
| P1 local harness core | PASS (19/19, real DeepSeek channel) | `docs/execution/STAGE_REPORT_P1.md`, `docs/execution/P1_STATUS_MATRIX.md`, `evidence/p1_*.json` |
| P2 extensions (skills / MCP / market) | PASS (21/21) | `docs/execution/P2_REPORT.md`, `docs/execution/P2_SKILLS.md`, `docs/execution/P2_MCP.md` |
| P3 thesis studio | PASS (21/21) | `docs/execution/P3_REPORT.md`, `evidence/p3_gate.json` |
| P4 advanced research | PASS (15/15; ARC integration BLOCKED by upstream) | `docs/execution/P4_REPORT.md`, `docs/execution/P4-03-tooling-and-licence.md`, `evidence/p4_gate.json`, [ADR 0007](docs/adr/0007-workflow-executor-boundary.md) |
| P5 web / cloud control plane | PASS (21/21, pre-production only) | `docs/execution/P5_REPORT.md`, `docs/execution/P5-21-predeployment-checklist.md`, `evidence/p5_load.json`, [ADR 0008](docs/adr/0008-cloud-architecture.md) |
| P6 membership / billing / operator console | PASS (18/18, sandbox payments only) | `docs/execution/P6_REPORT.md`, `evidence/p6_gate.json` |
| P7 hardening / packaging / release candidate | PASS (23/23; Gate 7 = closed pilot yes, public release no) | `docs/execution/P7_REPORT.md`, `evidence/p7_sbom.json`, `evidence/p7_osv_audit.json`, `evidence/p7_installer.json`, `evidence/p7_pilot.json`, `evidence/p7_reproducible_build.json`, `evidence/p7_restore_drill.json` |

## Repository shape (v6)

```
apps/desktop            Tauri 2 shell (Rust) + workbench entry
apps/web                same workbench, static replay build + cloud console
apps/api                ASGI entrypoint for the cloud control plane
packages/workbench-ui   React components, design tokens
packages/contracts      rf.task.event.v1 in TypeScript and Python
runtime/adapters/openhands   bridge to the OpenHands SDK
runtime/harness         executor, policy, agent runner, project filesystem
runtime/sidecar         local Python IPC service (SQLite history + live runs)
runtime/thesis          thesis studio (docx, numbering, bibliography, evidence)
runtime/research        langgraph stage graph, manifest, verifier, budget, skills
runtime/extensions      skills / MCP / plugin model, installer, market registry
runtime/cloud           postgres control plane: auth, tenants, devices, sync, gateway
tests/{runtime-integration,security,contracts,unit,integration,cloud}
docs/{execution,adr,security}
scripts                 stage gates and probes (p0b_run, p3/p4 gates, p5 load probe)
```

## Test commands

```powershell
.venv\Scripts\python.exe -m pytest -q                              # 381 passed, 5 skipped
node_modules\.bin\tsc.cmd -p apps\desktop\tsconfig.json --noEmit   # 0 errors
node_modules\.bin\tsc.cmd -p apps\web\tsconfig.json --noEmit       # 0 errors
node apps\desktop\scripts\build.mjs                                # desktop bundle
node apps\web\scripts\build.mjs                                    # console bundle
.venv\Scripts\python.exe apps\desktop\scripts\p4_gate.py           # research gate
.venv\Scripts\python.exe scripts\p5_load_probe.py                  # cloud latency baseline
```

`cargo build --release` must be re-run after any frontend change: the bundle is
compiled into the executable.

## Model channel

Provider: DeepSeek official API, base URL `https://api.deepseek.com`, model
`deepseek-flash` (present in the live `/models` listing, no fallback needed). The key
is read from `DEEPSEEK_API_KEY` only: never written to a file, never committed, never
printed in a report. `runtime/llm_provider.py` masks it as
`keyPresent`/`keyLength`/`keyPrefix` for diagnostics. The earlier Bailian
`403 AccessDenied.Unpurchased` stays recorded as an entitlement block
(`docs/execution/P0D-01-model-access.md`); nothing about that diagnosis was rewritten.

## Blockers and deviations

| ID | Item | Status |
|---|---|---|
| BLOCK-1 | AutoResearchClaw has no installable upstream (`autoresearchclaw`/`cr-cli` 404, `researchclaw` depends on an unpublished `cr-cli`) | documented in `P4_REPORT.md` + `evidence/p4_arc_audit.json`; the pipeline ships on LangGraph + a local runner instead |
| BLOCK-2 | `lmnr-claude-code-proxy` is `LicenseRef-Proprietary` | resolved by decision ([ADR 0003](docs/adr/0003-proprietary-transitive-dependency.md)): excluded from the shipped runtime, proven removable |
| BLOCK-3 | Rust toolchain lives in `.tools/` inside the repo | reproducible, not the default developer experience |
| DEV-1 | Cloud device connector is Python (sidecar), not a Rust task | documented in ADR 0008; no local port is opened |
| DEV-2 | No paid model upstream for the gateway | budget/ledger proven at reserve/settle level only; unknown cost is `null`, never `0` |
| DEV-3 | Latency numbers are workstation baselines | `evidence/p5_load.json` marks `notACloudMeasurement: true` |

## P1-13 closure (2026-11-07)

The deadline requirement is proven against a real model turn, not an injected idle
adapter: `task.failed {classification: timeout}`, `tasks.state = failed`, no surviving
process, no file written after the terminal event. Two product defects surfaced during
that run and were fixed (stderr backpressure, parent-first orphan). Evidence:
`evidence/p1_deadline_probe.json`, `docs/execution/P1-13-real-model-deadline.md`.

## P4 gate (2026-11-07)

- 15/15 P4 tasks PASS; ARC integration BLOCKED by a real audit (PyPI 404 / unpublished dependency).
- `evidence/p4_gate.json`: 11/11 checks true, real run `rr_1c7cfbce73dd4dc1`, verified 6 / mismatch 0.

## P5 gate (2026-11-08)

- 21/21 P5 tasks PASS; `pytest -q` 381 passed / 5 skipped (cloud suite now inside `testpaths`).
- Console bundle 7 619 907 B built; ASGI entrypoint boots from environment only.
- `evidence/p5_load.json`: `ok: true`, worst P95 64.03 ms at concurrency 8 (local, not cloud).
- Multi-user web→desktop e2e passes with a real WebSocket handshake and a real PostgreSQL.
- Next: P6 (membership / billing / operator console), sandbox payments only.

## P6 gate (2026-11-08)

- 18/18 P6 tasks PASS; `pytest -q` 426 passed / 5 skipped, cloud suite 128 passed.
- `evidence/p6_gate.json`: `ok: true` (`sha16 5f69e3730ce63fca`), four checks true
  (P6 suites, plan catalogue, live gateways refused, billing bundle).
- The commercial drill buys pro in the sandbox, settles 2M + 1M tokens for 560 credits,
  refunds, returns to free, then expires: `past_due`, `previousPlan team`.
- Deletion is policy-explicit: a shared workspace is transferred to another member,
  a solo one is deleted with the account.

## P7 gate (2026-11-08)

- 23/23 P7 tasks PASS; `pytest -q` 564 passed / 6 skipped / 570 collected in 259.54 s.
- The suite count moved from 528 to 570 because `pytest.ini` now uses `testpaths = tests`:
  the root-level P7 suites were never part of the default run before, so the earlier
  522 figure did not cover them.
- Twelve real defects fixed, two worth remembering: five sync routes accepted a non-member
  (`1a039f5`), and a damaged store used to be silently recreated instead of refused.
- `evidence/p7_sbom.json` (657 components, `lmnr-claude-code-proxy@0.2.0` excluded from
  distribution), `evidence/p7_osv_audit.json` (46 advisories, 4 upgrades, 6 remaining),
  `evidence/p7_installer.json` (10 240 B setup built by `csc.exe`), `evidence/p7_pilot.json`
  (two device identities, each sees only its own offer), `evidence/p7_reproducible_build.json`
  (two builds byte-identical), `evidence/p7_restore_drill.json` (independent instance,
  matching checksums).

## Next stage

Nothing is outstanding on the 161-task board. Public release still needs four things a
human must sign: licence texts for nine components, a real payment channel and contracting
entity, a privacy policy, and the custodian of the update signing key. See
`docs/execution/P7-22-compliance-review.md`. Real payment gateways, cloud object storage,
operator RBAC and orphan `usage_hold` reclamation stay out of scope until separately
authorised.

## Release-readiness remediation (2026-11-09 → 2026-11-11, tasks A-G)

| Task | State | Deliverable | Commit |
|---|---|---|---|
| A missing licence texts | PASS — `missingLicenceText = 0`, 10/10 licence gate checks | `third_party/licences/**`, `docs/execution/P7-A-licences.md`, `evidence/p7_licences.json` | `34ababe` |
| B installer compatibility | PASS with 2 BLOCKED (HKCU visibility, second machine) | `apps/desktop/scripts/p7_installer.py`, `evidence/p7_installer_compat.json` (26/26) | `e0d3524` |
| C deployment kit | PASS (local / isolated only) | `deploy/**`, `docs/execution/P7-C-deployment.md`, `evidence/p7_deploy.json` (19/19) | `e037561` |
| D legal drafts | PASS (all DRAFT, HUMAN REVIEW REQUIRED) | `docs/legal/**`, `tests/test_compliance_docs.py` | `9ace364` |
| E update signing | PASS — multi-key rotation implemented; Authenticode certificate BLOCKED | `runtime/updater.py`, `scripts/p7_signing_key.py`, `docs/execution/P7-E-signing-runbook.md`, `evidence/p7_update_signing.json` (15/15) | `0d41eb9` |
| F product integrity | PASS — ARC verified from source; **not integrated**; P4 record corrected | `scripts/p7_arc_verify.py`, `scripts/p7_feature_matrix.py`, `docs/execution/P7-F-product-integrity.md` | `4c7b578` |
| G final delivery | PASS — 612 passed / 6 skipped, all gates green | `RELEASE_READINESS_REPORT.md` | this commit |

GO/NO-GO (see `RELEASE_READINESS_REPORT.md`): internal testing **GO**, closed pilot **GO with conditions**,
public release **NO-GO** (no code-signing certificate, legal texts unreviewed, business entity/payment/ICP/
generative-AI registration outstanding, AutoResearchClaw not integrated, 6 residual advisories, no cloud or
second-machine validation).

Nothing was purchased, deployed to production, charged for, or publicly distributed in this remediation.

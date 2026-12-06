# ResearchForge — Development Tracker

Updated 2026-12-02. Status vocabulary: `NOT_STARTED`, `IN_PROGRESS`, `PASS`, `PARTIAL`,
`NOT_VERIFIED`, `BLOCKED`, `FAIL`.

| ID | Task | Depends on | Files | Impl | Test | Acceptance | Evidence |
|---|---|---|---|---|---|---|---|
| P0 | Baseline evidence (git, fsck, inventory) | — | `docs/architecture/master_release/*` | PASS | PASS | PASS | `MAINLINE_*`, `SIDELINE_*`, `REPOSITORY_CHANGE_INVENTORY.md` |
| P1 | Full backup + verification + restore drill | P0 | `E:\ResearchForge_Backups\...` | PASS | PASS | PASS | `BACKUP_AND_RECOVERY_REPORT.md` |
| P2 | Baseline docs | P1 | `MASTER_DEVELOPMENT_BASELINE.md`, `MASTER_ROADMAP.md`, this file, `REPOSITORY_STRATEGY.md` | PASS | n/a | PASS | this set |
| P3 | Sideline recovery classification | P1 | sideline working tree | PASS | PASS | PARTIAL | `SIDELINE_RECOVERY_REPORT.md` |
| RC21.1 | Evidence-graph API + 4 pages | P2 | `runtime/sidecar/server.py`, `packages/contracts/ts/*`, `apps/web/src/live-client.ts`, `apps/desktop/src/client.ts`, 4 page files, `Workbench.tsx`, `nav.ts` | PASS | PASS (10 API tests) | PASS | `RC21_PRODUCTIZATION_REPORT.md` |
| RC21.2 | Models.tsx types + build | P2 | `Models.tsx`, `apps/web/scripts/build.mjs` | PASS | PASS (`tsc`, bundle) | PASS | `FRONTEND_DESKTOP_ACCEPTANCE.md` |
| RC21.3 | Project RBAC | P2 | `runtime/security/rbac.py`, `store.py` (v33), `server.py`, `tests/integration/test_rc21_rbac.py` | PASS | PASS (10 tests) | PASS | `RBAC_SECURITY_REPORT.md` |
| RC21.4 | Python execution boundary | P2 | `tests/integration/test_rc21_python_execution_boundary.py` | PASS | PASS (5 tests) | PARTIAL | `PYTHON_EXECUTION_SECURITY_REPORT.md` |
| RC21.5 | Model gateway | P2 | (audit only) | PASS | PARTIAL | NOT_VERIFIED | `MODEL_GATEWAY_ACCEPTANCE.md` |
| RC21.6 | Literature engine | P2 | `literature_verify.py` (provenance link fix) | PASS | PASS (3 live + offline) | PASS | `LITERATURE_ENGINE_ACCEPTANCE.md` |
| RC21.7 | Durable reliability | P2 | (audit only) | PASS | PASS | PASS | `DURABLE_RELIABILITY_REPORT.md` |
| RC21.8 | Product experience | RC21.1 | nav/pages | PASS | PARTIAL | PARTIAL | `FRONTEND_DESKTOP_ACCEPTANCE.md` |
| RC21.9 | Full regression | RC21.1–21.8 | tests | PASS | PASS | PASS | `FULL_REGRESSION_REPORT.md` |
| RC21.10 | Install/upgrade/rollback | RC21.3 | release service | PASS | PASS (test env) | PASS | `INSTALL_UPGRADE_ROLLBACK_REPORT.md` |
| RC21.E2E | Closed-loop research run | RC21.1 | research loop | PASS | PASS | PASS | `END_TO_END_RESEARCH_REPORT.md` |
| v1.0.0 | Release decision | all | — | — | — | CONDITIONAL GO | `FINAL_INDEPENDENT_ACCEPTANCE.md` |
| v1.0.0-gates | 15 release gates + upload prep | v1.0.0 | — | — | PASS | CONDITIONAL GO | `V1_RELEASE_READINESS.md` |
| RC21-F1 | Rust/Tauri build + desktop run | v1.0.0 | `apps/desktop` (no source change) | PASS | PASS (cargo 9, NSIS, live run) | PASS (build/run) / PARTIAL (install) | `final_closure/RUST_TAURI_BUILD_REPORT.md`, `DESKTOP_INSTALLATION_REPORT.md` |
| RC21-F2 | Python execution boundary (plan A) | RC21.4 | `runtime/thesis/data_analysis.py`, `tests/integration/test_rc21_python_execution_boundary.py` | PASS | PASS (6) | PASS | `PYTHON_EXECUTION_BOUNDARY.md` |
| RC21-F3 | Licence audit + release docs | v1.0.0 | `CHANGELOG.md`, `THIRD_PARTY_NOTICES`, `final_closure/*` | PASS | PASS (232/4/409) | PARTIAL / BLOCKED | `THIRD_PARTY_LICENSE_AUDIT.md`, `LICENSE_REVIEW.md` |
| RC21-F4 | Root temp file disposition | v1.0.0 | 37 files (2 kept / 35 archived) | PASS | PASS (hash 35/35) | PASS | `TEMP_FILES_DISPOSITION.csv` |
| RC21-F5 | Real model call verification | v1.0.0 | — (audit only) | — | — | NOT_VERIFIED / BLOCKED | `MODEL_CALL_VERIFICATION.md` |
| RC21-F6 | Final regression | all | tests | PASS | PASS (963 passed) | PASS (local) | `FINAL_REGRESSION_REPORT.md` |
| UI-DARK-2.0 | Desktop dark harness UI 2.0 | v1.0.0 | `packages/workbench-ui/*`, `docs/architecture/ui_dark_harness/*` | PASS | PASS (`tsc` web/desktop, web/desktop build, cargo release, 25-page runtime screenshots, refined density/collapse retest) | PASS (UI) / NOT VERIFIED (ESLint, component tests) | `docs/architecture/ui_dark_harness/FINAL_UI_ACCEPTANCE.md`, `UI_TEST_REPORT.md`, `screenshots/*-refined.png` |
| UI-FREEZE | UI 2.0 freeze + release-closure retest | UI-DARK-2.0 | `packages/workbench-ui/src/tokens.css`, `scripts/p7_runtime_closure.py`, `runtime/requirements-desktop.txt`, `THIRD_PARTY_NOTICES`, UI/release docs | PASS | PASS (`tsc` 0 errors, web/desktop build, cargo release 1m55s, 25/25 routes, 0 overflow, composer/keyboard/sidebar retest, contrast 5.15, Python boundary 6 passed) | PASS (UI freeze) / PARTIAL (NSIS install exit 2) / NOT_VERIFIED (DPI, ESLint, component tests) / BLOCKED (LICENSE, real model) | `UI_TEST_REPORT.md` §12, `FINAL_UI_ACCEPTANCE.md` §8, `RESPONSIVE_AUDIT.md` §8, `screenshots/freeze-*.png` |
| v1.0.0-closure | Final release gate decision | RC21-F* | — | — | — | CONDITIONAL GO | `FINAL_RELEASE_GATE_MATRIX.md`, `V1_FINAL_RELEASE_DECISION.md` |

## Open blockers

| Item | Status | Why | Unblock |
|---|---|---|---|
| Real paid model verification | BLOCKED | no authorized paid key (`DEEPSEEK_API_KEY` unset; `ARK_API_KEY` present but paid use unauthorized) | explicit authorization + budget |
| Desktop/Tauri build | PASS | `cargo` 1.100.0 MSVC found; release + NSIS built | — |
| Desktop installer install | FAIL | NSIS silent install exit 2 again (2026-12-02, custom and default dirs; no files written) | verify on an interactive desktop / rebuild installer |
| MSI packaging | BLOCKED | WiX download fails (network) | writable cache + network |
| Project licence | BLOCKED | no LICENSE in repo; owner must decide | written decision from owner |
| Proprietary dependency | PARTIAL | `lmnr-claude-code-proxy` excluded from `runtime/requirements-desktop.txt` and generator; `lmnr` (Apache-2.0) remains | legal confirmation of remaining notices |
| Crossref live | BLOCKED | SSL unreachable this run | retry when network recovers |
| OCR for scanned PDFs | PARTIAL | no OCR engine installed | install OCR dependency |
| OS-level Python sandbox | PARTIAL | no container/AppContainer available | platform sandbox design |
| Semantic Scholar / arXiv live | NOT_VERIFIED | not exercised this round | run marked live tests |
| Windows 125%/150% + 4K UI | NOT_VERIFIED | host DPI 96, max 1920×1080; cannot switch | test on real high-DPI/4K host |
| ESLint / component tests | NOT_VERIFIED | no ESLint or component-test toolchain in repo | decide whether to add; avoid low-value tests |
| Release version consistency | BLOCKED | `tauri.conf.json` / `Cargo.toml` still `0.1.2-rc1` while CHANGELOG declares 1.0.0 | owner decision + coordinated version bump before release |
| Runtime diagnostics endpoint | NOT_VERIFIED | runtime page shows `该宿主未提供诊断接口`; `DEEPSEEK_API_KEY` unset | track in runtime backlog, outside UI freeze |

## Rules

Only real execution changes a status to PASS. Reports without command output stay
NOT_VERIFIED. Failures are recorded, never hidden.

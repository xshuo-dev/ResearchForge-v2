# ResearchForge — Master Roadmap

Updated 2026-12-01. This replaces scattered stage plans as the single forward view.

## 1. Where the project is

| Phase | Scope | Status |
|---|---|---|
| RC1 | Conversation workspace / agent IDE | DONE (baseline commit `02cb69cf`) |
| RC2–RC4 | Harness runtime, infrastructure acceptance, real DeepSeek execution | DONE |
| RC5 / RC5.1 | DAG multi-agent scheduler, reliability fixes | DONE (18/18 reliability tests) |
| RC6.1 | Evidence graph | DONE |
| RC6.2 | Literature authenticity verification | DONE |
| RC6.3 | PDF extraction & grounding | DONE (OCR PARTIAL) |
| RC6.4 | Claim verification engine | Deterministic PASS; real-model NOT VERIFIED |
| RC6.5 | Multi-agent academic review | DONE |
| RC6.6 | Research quality evaluation | DONE |
| RC7 | Research workflow automation | DONE |
| RC8 | Intelligent paper revision | DONE |
| RC9 | Research project management | DONE |
| RC10 | Productization baseline | DONE |
| RC11 | Runtime integration & stabilization | DONE |
| RC12–RC20 | Project mgmt → literature → evidence → design → analysis → writing → quality → collaboration → closed loop | DONE (see `RC12_RC20_VERIFICATION.md`) |
| RC21 | Productization for v1.0.0 | **IN PROGRESS** |

## 2. RC21 workstreams

| ID | Workstream | Status | Gate |
|---|---|---|---|
| RC21.1 | Four missing workbench pages + evidence-graph API | DONE | real API, loading/error/empty states |
| RC21.2 | Frontend/desktop quality (Models.tsx types, typecheck, build) | DONE | `tsc` clean, web bundle builds |
| RC21.3 | Project-level RBAC | DONE | deny-by-default + audit, schema v33 |
| RC21.4 | Python execution security | PARTIAL | credentials stripped, timeout; no OS sandbox |
| RC21.5 | Model gateway | PARTIAL / NOT VERIFIED | routing + CostGuard verified; paid calls unauthorized |
| RC21.6 | Literature engine | PASS (Crossref/OpenAlex) | Semantic Scholar / arXiv not exercised live |
| RC21.7 | Durable reliability | PASS | durable + recovery suites |
| RC21.8 | Product experience | PARTIAL | new pages consistent; no visual regression suite |
| RC21.9 | Full quality acceptance | PASS | full regression recorded |
| RC21.10 | Install/upgrade/rollback | PASS (test env) | production deployment out of scope |

## 3. v1.0.0 release gates

1. Source complete on the mainline.
2. Web build passes. **PASS**
3. Desktop build passes. **NOT VERIFIED** (no Rust toolchain in this environment)
4. Migrations continuous v1..v33. **PASS**
5. Backup and restore verified. **PASS**
6. RBAC enforced server-side. **PASS**
7. Python execution boundary documented. **PASS (as a limitation)**
8. Model provider capability evidenced or marked. **PARTIAL**
9. Literature services evidenced. **PASS (Crossref/OpenAlex)**
10. Research loop runs end to end. **PASS (deterministic)**
11. DOCX/PDF delivery works. **PASS**
12. Dependency/licence review. **PARTIAL**
13. Install/upgrade/rollback rehearsed. **PASS (test env)**
14. Rollback plan documented. **PASS**
15. Independent acceptance says GO. **CONDITIONAL GO**

## 4. Next after RC21

- Close RC21.5 with an authorized, budgeted real-model run (claim verification + writing).
- Harden RC21.4 with an OS-level sandbox (AppContainer/job object or WSL container).
- Desktop build verification on a machine with the Rust toolchain.
- Then prepare the GitHub release package (still requires explicit approval to publish).

## 5. Explicit non-goals for RC21

New research features, runtime replacement, provider gateway redesign, UI redesign, and
production deployment are out of scope.

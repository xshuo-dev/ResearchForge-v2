# End-to-End Research Loop — Real Run

Date: 2026-12-01

## 1. How it was run

The production sidecar was started as a real HTTP process (per-launch token, loopback), a
project + thesis workspace was created through the API, real rows were written to SQLite
(literature record, claim, source, evidence, locator, links, study design, dataset, analysis
run, thesis chapters), and then one request started the loop:

```
POST /v1/thesis/{project}/research-loop
{"topic": "catalyst", "paperRef": "paper.md", "format": "docx"}
```

Script: `.work/_rc21_e2e.py` (reuses the RC20 integration harness).
Raw output: `E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\reports\e2e_research_loop.json`.

## 2. Result — 8/8 steps completed

| # | Step | State | Real detail |
|---|---|---|---|
| 1 | literature | completed | searchRuns=1, works=1 |
| 2 | evidence | completed | claims=1, evidence=1, sources=1 |
| 3 | design | completed | designs=1 |
| 4 | analysis | completed | datasets=1, runs=1 |
| 5 | writing | completed | chapters=11, written=11 |
| 6 | quality | completed | verdict=PASS, reasons=[] |
| 7 | collaboration | completed | findings=2, conflicts=1, failedTasks=0 |
| 8 | delivery | completed | DOCX 37,075 bytes, sha256 `8d1fc0d6…e1e544`, file exists |

Run record: `loop_6363b5eb2a354fc7`, `state=completed`, `completedSteps=8`, `blockedSteps=0`,
`failedSteps=0`.

## 3. Negative path (honesty check)

The same suite also verifies the opposite: with no literature, the loop returns
`state=partial` with `literature` and `delivery` marked `blocked` and a reason — it does not
invent content. After the missing record is added, `resume` completes the remaining steps.

```
tests/integration/test_rc20_research_loop_integration.py::test_blocked_loop_reports_partial_and_resumes
```

## 4. What is real vs. what is not

| Element | Nature |
|---|---|
| HTTP sidecar, token auth, route dispatch | real |
| SQLite rows for every step | real |
| DOCX file and sha256 | real |
| Quality/collaboration engines | real deterministic implementations |
| Model-generated prose | **not used** — chapters were seeded text; no model call |

The loop's *orchestration* is proven end to end. Its *model-dependent writing quality* is not
claimed and remains NOT VERIFIED until an authorized model run exists.

## 5. Verdict

Deterministic end-to-end research loop: **PASS**.

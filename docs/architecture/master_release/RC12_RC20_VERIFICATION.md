# RC12–RC20 — Re-verification on the Mainline

Date: 2026-12-01. Every number below was re-measured this round; historical reports were not
copied.

## 1. Stage-by-stage

| Stage | Capability | Key modules | Tests (re-run) | Status |
|---|---|---|---|---|
| RC12 | Research project management, NL project creation | `project_manager.py` (1,132 LOC) | **43 passed** | PASS |
| RC13 | Literature search / import / reading | `literature.py`, `literature_search.py`, `literature_reader.py`, `document_import.py` | **24 passed** | PASS |
| RC14 | Evidence graph entities (Paper/Claim/Evidence/RQ/Finding) | `evidence_graph.py` (1,258 LOC) | **27 passed** | PASS |
| RC15 | Study design (gaps, questions, hypotheses, designs) | `study_design.py` | **24 passed** | PASS |
| RC16 | Data analysis engine | `data_analysis.py`, `analysis_runner.py` | **23 passed** | PASS |
| RC17 | Thesis workspace, writing, versions, DOCX/PDF | `service.py`, `writing.py`, `docx.py`, `pdf_export.py` | **17 passed** | PASS |
| RC18 | Quality gate, citation/claim verification, rework | `quality_gate.py`, `quality_evaluator.py`, `claim_verifier.py` | **15 passed** | PASS (deterministic) |
| RC19 | Multi-agent collaboration | `collaboration.py`, `review_engine.py` | **13 passed** | PASS |
| RC20 | Closed research loop | `research_loop.py` | **9 passed** | PASS |

Command:

```
$ .venv\Scripts\python.exe -m pytest tests -q -k "rc12 or ... or rc20"
195 passed, 1203 deselected in 62.00s
```

## 2. Integration, not isolated modules

The RC20 run proves the modules are wired together: one HTTP request drives literature →
evidence → design → analysis → writing → quality → collaboration → delivery, and every step
reads real database state (see `END_TO_END_RESEARCH_REPORT.md`).

## 3. Honest caveats

| Item | Status | Note |
|---|---|---|
| RC6.4 real-model claim verification | NOT VERIFIED | unchanged: no authorized paid model call |
| RC18 quality gate model scoring | PARTIAL | deterministic scoring verified; model-assisted path not exercised live |
| RC13 Semantic Scholar / arXiv | NOT VERIFIED | Crossref/OpenAlex verified live |
| RC16 OS-level sandbox | PARTIAL | subprocess isolation only |

These caveats were already true at their stages; RC21 does not silently upgrade them.

## 4. Code-level checks

- `SCHEMA_VERSION = 33`, migrations v1..v33 present and continuous.
- 172 route conditions in `runtime/sidecar/server.py`.
- No stage module is a stub: each has real SQL/file/HTTP work and a dedicated test file.
- No `pass`-only placeholder was found in the stage modules.

## 5. Verdict

RC12–RC20: **PASS** as deterministic, database-backed implementation. Model-dependent paths
remain **NOT VERIFIED** and are reported as such.

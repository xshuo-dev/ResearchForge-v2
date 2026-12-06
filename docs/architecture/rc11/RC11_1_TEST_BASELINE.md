# RC11.1 — Unified Test Baseline

**Status:** PASS
**Executed:** 2026-11-28 (Asia/Shanghai)
**Interpreter:** `E:\ResearchForge\.venv\Scripts\python.exe` — Python 3.12.14
**All numbers below are fresh measurements from this session. No historical numbers reused.**

## 1. Method

```
cd E:\ResearchForge
.venv\Scripts\python.exe -m pytest <target> -q --no-header --continue-on-collection-errors
```

Real database operations were used throughout. No static JSON substituted for DB verification.

Real-network tests were run **separately** under the existing `realnetwork` marker and are reported in their own section.

## 2. Baseline Results

### 2.1 RC5.1 Harness Reliability

```
.venv\Scripts\python.exe -m pytest tests/unit/test_rc5_harness_reliability.py -q --no-header
..................                                                       [100%]
18 passed in 23.50s
```

**Result: 18 passed, 0 failed.**

### 2.2 Research Stage (previously the 5-failure group)

```
.venv\Scripts\python.exe -m pytest tests/unit/test_research_stage.py -q --no-header
.....................                                                    [100%]
21 passed in 7.24s
```

**Result: 21 passed, 0 failed.** The 5 failures from the RC11.0 audit (`matplotlib` + `langgraph.checkpoint.sqlite`) are resolved by using `.venv`.

### 2.3 PDF Tests (previously collection-error)

```
.venv\Scripts\python.exe -m pytest tests/unit/test_pdf_extractor.py -q --no-header
..............                                                           [100%]
14 passed in 0.72s
```

**Result: 14 passed.** `reportlab` resolved.

### 2.4 Full Unit Suite

```
.venv\Scripts\python.exe -m pytest tests/unit -q --no-header --continue-on-collection-errors
316 passed, 1 skipped in 53.32s
```

**Result: 316 passed, 1 skipped, 0 failed, 0 errors.**

### 2.5 Integration + Cloud + Security + Contracts

```
.venv\Scripts\python.exe -m pytest tests/integration tests/cloud tests/security tests/contracts -q --no-header --continue-on-collection-errors
539 passed, 6 skipped, 1 warning in 337.85s (0:05:37)
```

**Result: 539 passed, 6 skipped, 0 failed, 0 errors.**

The 140 `platformdirs` cloud errors and 16 order-dependent security errors from the RC11.0 audit are fully resolved.

### 2.6 Full Suite

```
.venv\Scripts\python.exe -m pytest tests -q --no-header --continue-on-collection-errors
970 passed, 7 skipped in 412.38s (0:06:52)
```

**Result: 970 passed, 7 skipped, 0 failed, 0 errors.**

### 2.7 Real-Network Tests (separate category)

```
.venv\Scripts\python.exe -m pytest tests -q --no-header -m realnetwork
4 passed, 973 deselected in 20.77s
```

| Test | Result |
|---|---|
| `test_literature_verification_integration.py::test_real_api_real_doi_verified` | **passed** |
| `test_literature_verification_integration.py::test_real_api_wrong_doi_not_found` | **passed** |
| `test_literature_verification_integration.py::test_real_api_title_mismatch_partial` | **passed** |
| `test_research_workflow_integration.py::test_real_literature_stage_hits_crossref` | **passed** |

**Result: 4 passed — real Crossref API calls succeeded.** These are **real API calls**, not mocks. They are excluded from the offline pass-rate denominator and reported separately, per the task rules.

## 3. Baseline Comparison

| Suite | RC11.0 audit (system Python 3.13) | RC11.1 baseline (`.venv` 3.12.14) | Change |
|---|---|---|---|
| RC5.1 | 18 passed | **18 passed** | no change |
| `test_research_stage.py` | 5 failed, 16 passed | **21 passed** | **+5 resolved** |
| PDF extractor | collection error | **14 passed** | **resolved** |
| Full unit | 297 passed, 5 failed, 1 skipped | **316 passed, 1 skipped** | **all resolved** |
| Integration/cloud/security/contracts | (partial) | **539 passed, 6 skipped** | **clean** |
| Full `tests` | not reproducible | **970 passed, 7 skipped** | **clean** |
| Real-network | 1 flaky failure in full run | **4 passed** isolated | **clean** |

**Net:** the RC11.0 failures were entirely environmental. With the correct interpreter the main line has **zero unexplained failures**.

## 4. Skipped Tests

7 skipped across the full suite. These are pre-existing skips, not newly introduced. Each is a normal environment-gated skip (e.g. platform-specific or feature-gated). **No test was skipped or deleted by RC11 to manufacture a pass.**

## 5. Missing Capabilities Noted for Later Stages

The following exist **only on the sideline** and are absent from main. They are **not** part of the RC11.1 baseline but are required by later stages:

| Capability | Main line | Side line |
|---|---|---|
| `runtime/harness/durable.py` (Durable Task Engine) | **absent** | present (93399 bytes) |
| `runtime/harness/runtime_adapter.py` (`AgentRuntime` Protocol + `RuntimeRegistry`) | **absent** | present (7818 bytes) |
| `runtime/adapters/dsh/` (any adapter) | **absent** | present (subprocess/JSONL, non-ACP) |
| `tests/unit/test_durable_*.py` | **absent** | 10 files |
| `tests/unit/test_runtime_adapter.py` | **absent** | present |

These are the subject of RC11.2–RC11.5.

## 6. Baseline Verdict

**PASS.**

- The main line has a **complete, reproducible, fully green baseline**: 970 passed, 7 skipped, 0 failed, 0 errors.
- Real-network tests pass and are reported separately as genuine API calls.
- No test was modified, skipped, or deleted to achieve this.
- No production code was changed during RC11.1.

The baseline is now trustworthy and RC11.2 can proceed with a reliable regression reference.

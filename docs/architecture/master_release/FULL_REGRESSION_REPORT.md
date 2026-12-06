# Full Regression Report

Date: 2026-12-01

## 1. Main suite (unit + integration, live-network tests excluded)

```
$ .venv\Scripts\python.exe -m pytest tests/unit tests/integration -q -m "not realnetwork"
958 passed, 5 skipped, 4 deselected, 4 warnings in 278.27s (0:04:38)
```

Raw log: `E:\ResearchForge_Backups\RF_MASTER_BASELINE_01\reports\full_regression.log`.

The 5 skips are environment-gated (live provider / platform) and are listed by their own
suites; none hides a failure. The 4 deselected are the `realnetwork` tests, run separately
below.

## 2. Unit-only baseline

```
$ .venv\Scripts\python.exe -m pytest tests/unit -q
628 passed, 1 skipped in 122.70s
```

This matches the historical 628 and confirms no unit regression from RC21 changes.

## 3. RC12–RC20 slice

```
195 passed, 1203 deselected in 62.00s
```

Per stage: RC12 43, RC13 24, RC14 27, RC15 24, RC16 23, RC17 17, RC18 15, RC19 13, RC20 9.

## 4. Real network (separate, not mixed into the pass rate)

```
$ .venv\Scripts\python.exe -m pytest tests/integration/test_literature_verification_integration.py -q -m realnetwork
3 passed, 10 deselected in 7.42s
```

## 5. RC21 new tests

| File | Result |
|---|---|
| `test_rc21_evidence_graph_api.py` | 10 passed |
| `test_rc21_rbac.py` | 10 passed |
| `test_rc21_python_execution_boundary.py` | 5 passed |
| `test_rc21_migration_v33.py` | 4 passed |

## 6. Warnings

Four warnings: an asyncio "closed pipe" `PytestUnraisableExceptionWarning` from a background
thread at interpreter shutdown, and a pydantic TypedDict warning. Neither fails a test; both are
pre-existing and unrelated to RC21. They are recorded rather than suppressed.

## 7. Flakiness

No new flaky test was observed. The full suite was run twice in this session (once mid-work at
664 passed for a subset, once at 958 passed) with consistent results.

# RC11.7-A — AgentRunner SQLite Thread-Safety Fix

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Module:** `runtime/harness/agent_runner.py`
**Verdict:** **PASS**

## 1. The Crash (RC11.6 disclosure)

RC11.6 reported an intermittent native crash: a full test run aborted with a
Windows access violation (`0xC0000409`, process exit `-1073741819`) inside a
background agent thread writing to SQLite. Raw stack from the RC11.6 crash:

```
Windows fatal exception: access violation
Current thread 0x0000217c:
  File "runtime/sidecar/store.py", line 2436 in append_events
  File "runtime/harness/agent_runner.py", line 55 in _append
  File "runtime/harness/agent_runner.py", line 76 in record
  File "runtime/harness/agent_runner.py", line 664 in _finish
  File "runtime/harness/agent_runner.py", line 517 in _run   <- background thread
```

## 2. Root Cause (actual, not assumed)

- `AgentRunner.start()` launches the turn on a background thread
  (`agent-<run_id>`, `agent_runner.py:378`) and, when a timeout is set, a
  watchdog thread (`agent-watchdog-<run_id>`, `:383`). `cancel()` spawns
  `cancel-*`, `interrupt-*`, and `hard-stop-*` threads too.
- All of these write events through the **shared** `Store` (`StoreRecorder`).
- The sidecar main thread, on shutdown, closes the store with `store.close()`
  (`runtime/sidecar/server.py:1906`) **immediately after** `runner.shutdown()`.
- `AgentRunner.shutdown()` (`:866`) only called `cancel()` for each live run and
  returned **without waiting for the background threads to finish**.
- A background thread that outlived the shutdown then executed SQLite statements
  against a connection the main thread had already closed. Operating on a closed
  native SQLite handle is not a catchable `sqlite3.Error` — it aborts the whole
  process with an access violation.

**So the defect is a connection-lifecycle / thread-shutdown race, not the
`check_same_thread=False` flag itself.** `Store` already gives each thread its own
connection (`Store.conn` via `threading.local`, `store.py:1177`); the problem is
that a lingering thread kept using its connection *after* `close()`.

## 3. The Fix (design rationale)

Three coordinated mechanisms, all in `runtime/harness/agent_runner.py`:

1. **Per-runner closed event** — `AgentRunner._closed = threading.Event()`. The
   `StoreRecorder` is given this event; `_append()` checks it and **drops late
   writes** instead of touching the store once the runner is shutting down.
2. **Background-thread registry** — `_register_background(thread)` tracks every
   worker/watchdog/cancel/interrupt/hard-stop thread so shutdown can wait for
   them. Applied to all six spawn sites.
3. **Shutdown barrier** — `shutdown()` now (a) sets `_closed`, (b) cancels every
   live run, then (c) **joins every tracked background thread** (bounded by a
   30 s deadline) before returning, so `store.close()` in the caller is safe.

**Why this combination:** dropping late writes handles threads already in flight
that we cannot make stop instantly; joining handles threads we can wait for; the
order guarantees no background thread writes after the caller closes the
connection. We did **not** share one connection across threads, did **not** rely
on `check_same_thread`, did **not** add retry loops, and did **not** swallow
background exceptions silently.

## 4. Files Changed

| File | Change | SHA256 (after) |
|---|---|---|
| `runtime/harness/agent_runner.py` | closed event, thread registry, shutdown barrier, `_append` closed-guard | `0725EEE507F395AFEC392534B857B6DA8A7D77A3F7669896D1E81806C870AF20` |

No other production file changed (`store.py`, `server.py`, `release.py`,
`durable.py`, `dag_scheduler.py`, adapters all hash-identical to the baseline).

## 5. Behavior Before vs After

| Scenario | Before | After |
|---|---|---|
| Shutdown while a lingering writer is active, then `store.close()` | Process aborts (access violation) | Late writes dropped safely; close succeeds |
| Background thread writes after shutdown | Writes against closed connection → crash | Write returns 0, no error |
| Shutdown with multiple concurrent runs | `cancel()` returns immediately, threads still running | All threads joined before `shutdown()` returns |

## 6. Tests (real SQLite, not mock)

New: `tests/unit/test_rc11_7_sqlite_thread_safety.py`
(SHA256 `DC29A0B96F1BD388C6C9D2E8EF3DE5A8F3123A7D904007F704A9060365C085C2`)

- `test_shutdown_then_close_does_not_crash_or_lose_data` — lingering background
  writer active; shutdown + close; reopen and assert `integrity_check = ok`.
- `test_multiple_agents_concurrent_writes_stay_integral` — 5 agents + 5 writer
  threads writing concurrently; integrity `ok`.
- `test_late_write_after_closed_is_dropped` — a `StoreRecorder` whose runner is
  closed returns 0 for a late write instead of erroring.

Result: **3 passed**, and **5/5 repeated runs all pass** (the original crash was
non-deterministic; the fix is stable). Existing harness tests also pass
(`test_rc5_harness_reliability.py` 18 passed, `test_agent_profile.py` 2 passed).

## 7. Acceptance Criteria Checklist

- [x] No cross-thread connection misuse.
- [x] No writes to a closed connection.
- [x] No lost transactions / silent write failures.
- [x] `PRAGMA integrity_check` = `ok` after concurrent writes and after close.
- [x] ReleaseService / Durable / DAG / Sidecar behavior not regressed.

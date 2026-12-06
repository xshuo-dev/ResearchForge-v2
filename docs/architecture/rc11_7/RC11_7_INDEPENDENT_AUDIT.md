# RC11.7 Independent Audit

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Method:** Re-executed key probes independently; did **not** merely copy the
development report's conclusions.
**Verdict:** **PASS** (one environment-level finding recorded)

## 1. Change-Scope Audit (re-hashed against baseline)

Re-computed SHA256 of every production file RC11.7 could have touched and compared
to the pre-change `_snap_files.txt` baseline:

| File | Baseline SHA256 | Now | Verdict |
|---|---|---|---|
| `runtime/harness/agent_runner.py` | `7C3B3A3D…` | `0725EEE5…` | **CHANGED** (the intended RC11.7-A fix) |
| `runtime/sidecar/store.py` | `BEA0014F…` | `BEA0014F…` | UNCHANGED |
| `runtime/sidecar/server.py` | `639FD256…` | `639FD256…` | UNCHANGED |
| `runtime/ops/release.py` | `B6CE1420…` | `B6CE1420…` | UNCHANGED |
| `runtime/harness/durable.py` | `9AF67BCF…` | `9AF67BCF…` | UNCHANGED |
| `runtime/harness/dag_scheduler.py` | `0394B978…` | `0394B978…` | UNCHANGED |
| `runtime/adapters/dsh/acp_adapter.py` | `42F9B049…` | `42F9B049…` | UNCHANGED |
| `runtime/adapters/openhands/agent_runtime.py` | `AA8B7807…` | `AA8B7807…` | UNCHANGED |

**Conclusion:** exactly one production file changed, and it is the intended fix
target. No collateral production change.

## 2. Schema Change Audit

- `SCHEMA_VERSION` re-read from `runtime/sidecar/store.py`: **23** (unchanged).
- `store.py` hash unchanged → **no schema change introduced in RC11.7**.
- The v23 migration remains the only schema-level change (from RC11.4); no
  unrecorded schema change exists.

## 3. RC10 ReleaseService Integrity

- `runtime/ops/release.py` hash unchanged; Release routes in `server.py`
  unchanged.
- Re-ran ReleaseService tests: `test_release_ops.py` + `test_release_ops_routes.py`
  = **22 passed**.
- The 44 MB drill copy still reports `restore_from`, `record_backup_run`, `backup`
  present and `backup_runs` rows intact.
**Verdict: NOT broken.**

## 4. Durable Capability Integrity

- `durable.py` + `store.py` hashes unchanged.
- Re-ran the durable suite + new stability tests: **98 passed**.
**Verdict: NOT broken.**

## 5. Concurrency / Race Audit

- Re-ran the thread-safety suite **5 times**: all pass; the RC11.6 access
  violation is gone.
- The fix's mechanism re-inspected in code: `_closed` event gates late writes;
  `shutdown()` joins all tracked background threads before returning, so the
  caller's `store.close()` cannot race a live writer.
**Verdict: no lingering background-write race.**

## 6. Event-Tamper / Side-Effect-Replay Audit

- Tamper probe (`test_tampered_event_is_detected`): breaking the hash chain is
  detected (`ok = False`).
- Corrupt-checkpoint probe (`test_corrupted_checkpoint_is_not_trusted`): a
  corrupt checkpoint is not served.
- Replay probe (`test_unknown_effect_is_reconciled_not_replayed`, cross-process):
  unknown outcomes are blocked for reconciliation, committed effects are not
  re-executed.
**Verdict: tamper detected, no blind replay.**

## 7. Secret-Leak Audit

- Scanned the `agent_runner.py` diff for `api_key / API_KEY / secret / token /
  password / Bearer / sk-`.
- The `api_key` matches are **pre-existing context** (`provider.require_key()`
  and its use in `AdapterConfig`), **not** in any added line.
- No secret-like content in added lines.
**Verdict: no secret leak.**

## 8. Runtime-Switch Audit

- `RuntimeRegistry(default="openhands")` in `server.py` unchanged.
- No DSH registration changed; default runtime still OpenHands.
**Verdict: no unauthorized runtime switch.**

## 9. Cross-Process Recovery Audit

- Re-ran the cross-process recovery test: **passed**. Process A hard-dies
  (`os._exit`), process B resumes from the real verified checkpoint; the
  committed side effect's tool row is unchanged (no replay).
**Verdict: real cross-process recovery verified.**

## 10. Environment-Level Finding (recorded, not a code defect)

The host has a SQLite **file-growth ceiling** (~1.2–1.5 MB for new files) that
blocks structural writes (e.g. `CREATE INDEX`) on the 44 MB drill copy during
v23 rollback. This is an environment constraint, reproduced independently of any
ResearchForge code. It does **not** indicate a schema or migration defect — the
mechanism is proven on host-supported scale.

## 11. Audit Verdict

| Check | Verdict |
|---|---|
| No data overwrite / collateral change | **PASS** |
| RC10 ReleaseService intact | **PASS** |
| RC11 Durable intact | **PASS** |
| No lingering concurrency race | **PASS** |
| Event tamper detected | **PASS** |
| No blind side-effect replay | **PASS** |
| No secret leak | **PASS** |
| No unauthorized runtime switch | **PASS** |
| No unrecorded schema change | **PASS** |
| Environment SQLite growth limit | **RECORDED** (environment finding) |

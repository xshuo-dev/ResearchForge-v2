# RC11 Baseline — Read-Only Verification

**Status:** FROZEN / READ-ONLY
**Executed:** 2026-11-28 (Asia/Shanghai)
**Main line:** `E:\ResearchForge`
**Side line:** `E:\ResearchForge-V2-SideLine`

All numbers below are fresh measurements from this session. No historical report numbers were reused.

## 1. Protection Verification

| Item | Main line | Side line |
|---|---|---|
| Branch | `fix/thesis-workspace-delivery-rc1` | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| RC1 baseline `02cb69c...` is ancestor of HEAD | YES (`git merge-base --is-ancestor` returned 0) | YES |
| Modified files | 21 | 18 |
| Untracked files | 138 | 133 |
| Deleted files | **0** | **2504** |

**Conclusion:** Both trees share the same branch and HEAD. RC1 remains an ancestor. The main line has no deletions. The side line is a **partial checkout** with 2504 deleted files (`apps/`, `deploy/`, `requirements.lock.txt`, `third_party/licences`, `runtime/ops/release.py`, and more).

No commit, merge, reset, clean, or rebase was performed. No product code, test, DB, schema, or config was modified.

## 2. Schema Version Baseline

| | Main line | Side line |
|---|---|---|
| `SCHEMA_VERSION` | **22** (`runtime/sidecar/store.py:64`) | **23** (`runtime/sidecar/store.py:73`) |
| Declared tables | 50 | 56 |
| Store `StoreError` guard | `store.py:1091` | `store.py:1261` |

Side-only tables (verified by diffing `CREATE TABLE` statements):

- `event_heads`
- `external_effects`
- `schema_migration_meta`
- `task_checkpoints`
- `task_idempotency`
- `tool_invocations`

Live schema version is derived from `MAX(version)` in `schema_migrations`, **not** from `settings` or `PRAGMA user_version`. This was confirmed by reading `Store.schema_version` at `runtime/sidecar/store.py:1082`.

## 3. Runtime Adapter Baseline

### 3.1 Production wiring — both trees are identical in structure

| | Main line | Side line |
|---|---|---|
| `server.py` constructs `AgentRunner(...)` directly | `runtime/sidecar/server.py:134` | `runtime/sidecar/server.py:132` |
| `server.py` constructs `DagScheduler(store, self.agent)` directly | `runtime/sidecar/server.py:167` | `runtime/sidecar/server.py:162` |
| `AgentRuntime` referenced in `server.py` | **0** | **0** |
| `dag_scheduler.py` calls `self.agent.start(...)` directly | `:506` | `:506` |

**Conclusion:** `AgentRuntime` is **NOT wired into the production path in either tree.** Both sidecar and DAG bypass it. This is a hard requirement for RC11 and is currently unmet on both lines.

### 3.2 Module existence

| Module | Main line | Side line |
|---|---|---|
| `runtime/harness/durable.py` | **MISSING** | present (93399 bytes) |
| `runtime/harness/runtime_adapter.py` | **MISSING** | present (7818 bytes) |
| `runtime/adapters/dsh/` | **MISSING** | present (`runtime_adapter.py` 33435 bytes) |
| `runtime/adapters/openhands/adapter.py` | present (20786 bytes) | present |
| `runtime/adapters/openhands/runtime_adapter.py` | **MISSING** | present (25105 bytes) |
| `runtime/ops/release.py` | present (12641 bytes) | **MISSING** |

### 3.3 DSH adapter ACP check

Side `runtime/adapters/dsh/runtime_adapter.py`:

- `profile: str = "headless"` (`:67`)
- Launches via `subprocess.Popen` (`:123`) with `--profile` (`:86-87`)
- Emits JSONL events: `session`, `status`, `text`, `final`
- **ACP methods `session/new`, `session/resume`, `prompt`, `cancel` are NEVER called.**

**Conclusion:** The side DSH adapter is a **subprocess JSONL adapter**, not a real ACP adapter. RC11.3 must build genuine ACP integration. Current status: **BLOCKED for real ACP.**

### 3.4 OpenHands Session / Checkpoint Recovery

**Side** (`runtime/adapters/openhands/runtime_adapter.py`) — real resume capability present:

- Reads verified durable checkpoint from `task_checkpoints` (`:473`)
- Verifies checkpoint digest and event hash
- Checks conversation `base_state.json` (`:467`)
- Passes `resume_context` and `resume_existing` to `AgentRunner.start` (`:249-250`)

**Main** (`runtime/adapters/openhands/adapter.py`) — **no resume capability**. The only matches for `resume|session|checkpoint|base_state` are comments at `:308` and `:320`. No `task_checkpoints`, no `base_state`, no `resume_context`.

**Conclusion:** Side's OpenHands resume logic **must be adapted into main**, but main's adapter structure differs, so it is **ADAPT**, not a straight copy.

### 3.5 `AgentRunner.start` signature diff

Main (`runtime/harness/agent_runner.py:266`):

```
project_id, title, prompt, *, approval_mode, max_iterations,
timeout_seconds, expected_output_files, workspace_dir,
enforce_write_scope, dag_id, agent_name
```

Side (`runtime/harness/agent_runner.py:267`) adds:

```
task_id, model, resume_context, resume_existing
```

Side also changes `model_override = str(model or saved.get("model") or "")`; main uses `str(saved.get("model") or "")`.

## 4. Release Service Baseline

**Main line:** complete.

- `runtime/ops/release.py` exists (12641 bytes, SHA256 `B6CE1420F9DFD1FB96DBC27428790422451EAE476A8C2D7373426F7712851C20`)
- `ReleaseService` constructed at `runtime/sidecar/server.py:155`
- 7 routes wired at `server.py:1387-1422`:
  - `GET /release/manifest` (`:1387`)
  - `GET /release/health` (`:1390`)
  - `GET /release/metrics` (`:1395`)
  - `GET /release/preflight` (`:1398`)
  - `GET /release/backups` (`:1403`)
  - `POST /release/backup` (`:1407`)
  - `POST /release/<id>/restore` (`:1414`)
- Store methods: `backup` (`:1138`), `restore_from` (`:1151`), `table_names` (`:1203`), `row_count` (`:1211`), `record_backup_run` (`:1221`), `list_backup_runs` (`:1253`), `llm_call_stats` (`:1260`)

**Side line:** **MISSING entirely.**

- No `runtime/ops/` directory
- Zero `release` route matches in `server.py`
- No `ReleaseService`

**Conclusion:** Main is the only line with a ReleaseService. It **must survive RC11** and cannot be replaced by side code. Side's `Store` lacks `table_names`, `row_count`, `record_backup_run`, `list_backup_runs`, and `llm_call_stats`, so any side-derived store code must not overwrite main's store wholesale.

## 5. Fresh Test Evidence (this session)

All tests ran in isolated temp mirrors. No live DB or user data was touched.

**Mirrors used:**
- Main: `C:\Users\<user>\AppData\Local\Temp\rf_rc11_main_802672c3`
- Side: `C:\Users\<user>\AppData\Local\Temp\rf_rc11_side_e6dc4634`

**Mirror completeness note:** The initial mirrors omitted `third_party/licences`, `deploy/`, `apps/`, `docs/`, `scripts/`, and `workspaces/`. Those omissions caused apparent failures that were **mirror artifacts, not code defects**. After completing the mirror, those tests passed. This is documented in `RC11_TEST_FAILURE_ANALYSIS.md`.

### 5.1 Side line

| Suite | Command target | Result |
|---|---|---|
| P2 runtime contract/adapter | `test_runtime_contract_shared.py`, `test_runtime_adapter.py`, `test_dsh_runtime_adapter.py` | **64 passed** |
| P3 durable unit | 10 `test_durable_*.py` files | **80 passed** |
| P3 durable integration | 4 durable integration files | **21 passed** |
| RC5.1 | `tests/unit/test_rc5_harness_reliability.py` | **18 passed** |
| Full unit (excl. PDF) | `tests/unit` | **5 failed, 427 passed, 1 skipped** |
| Full suite | `tests` | **51 failed, 795 passed, 15 skipped, 183 errors** |

### 5.2 Main line

| Suite | Result |
|---|---|
| RC5.1 `tests/unit/test_rc5_harness_reliability.py` | **18 passed** |
| `tests/unit/test_research_stage.py` | **5 failed, 16 passed** |
| Full suite (excl. PDF) | **9 failed, 746 passed, 11 skipped, 146 errors** |

### 5.3 PDF collection

Both trees: `tests/unit/test_pdf_extractor.py` → `ModuleNotFoundError: No module named 'reportlab'` (collection error). PDF tests are **NOT VERIFIED** in this environment.

## 6. Key File Hashes (SHA256)

### Main line

| File | Bytes | SHA256 |
|---|---|---|
| `runtime/sidecar/store.py` | 129674 | `947D8C00B10939D2CF12EBFCF0E6F9D035DD70B191DAAC414C83FFAD00FD1533` |
| `runtime/sidecar/server.py` | 94745 | `F54A30CE6C3D4F46B222ED98355E9563C9160F7301F01E0813F54AB8FEDAD563` |
| `runtime/harness/agent_runner.py` | 36163 | `7C3B3A3D128148AF747846C3C34A603751CE11C29291123EBF7A71EA4DE01695` |
| `runtime/harness/dag_scheduler.py` | 40524 | `4DE99E7685B6CAB5B5376D2E648B682D364512D0852986BCD0BC70C4C6F82E5C` |
| `runtime/ops/release.py` | 12641 | `B6CE1420F9DFD1FB96DBC27428790422451EAE476A8C2D7373426F7712851C20` |
| `runtime/adapters/openhands/adapter.py` | 20786 | `6BCE279B919F7377A65A07F108D272A8E205BE46137626A07DE986F04782E042` |
| `tests/unit/test_rc5_harness_reliability.py` | 24464 | `95F950E5080A847020D5E1AC541E74373645D8B2DB2C87F8AFA2F25FE3B95E0C` |
| `tests/unit/test_research_stage.py` | 12617 | `DE66153119188076C74B660BD305BC33FA2002778DA7A1931DFB5D56B9904DFE` |

### Side line

| File | Bytes | SHA256 |
|---|---|---|
| `runtime/sidecar/store.py` | 157671 | `A4C8DE988B434182B1DB4339D2DD350685CD0465078473B75CD980A02DEA5166` |
| `runtime/sidecar/server.py` | 92362 | `2798A2D8C1C9B73FFC80A7893A4D0954ED6208C1A1F918A7663A92DFC4C21FFA` |
| `runtime/harness/agent_runner.py` | 36806 | `1584316319116E9DE4E20C51AF3E2B825A8774935661162EB8469DDDC43ABC62` |
| `runtime/harness/dag_scheduler.py` | 40524 | `4DE99E7685B6CAB5B5376D2E648B682D364512D0852986BCD0BC70C4C6F82E5C` |
| `runtime/harness/durable.py` | 93399 | `6BF627BBB3AD425B717718820F40583878FE1B52075FF11283C840DCBA9B592C` |
| `runtime/harness/runtime_adapter.py` | 7818 | `5769998912EB4A6EC8015A3C9AC0938E24ACBB5B18988302DFCB1EAA2A9603F2` |
| `runtime/adapters/dsh/runtime_adapter.py` | 33435 | `E57AC9103E892BF0AB202F744CC1CA9BE4B1954B0BFF96AAE3CD804BF8BBCCA4` |
| `runtime/adapters/openhands/runtime_adapter.py` | 25105 | `62EE11389EDA4436FE66B762D54A2382F4DB8A3A4275AA65B3310F92FD9AA76A` |
| `tests/unit/test_rc5_harness_reliability.py` | 24726 | `61485EE171ECCF82A9A7442A38941FB87574D8CBA93A942925780FCA92ECFDDC` |
| `tests/unit/test_runtime_adapter.py` | 13743 | `31249093C917F44D9AE1E6FD58F27B19D5CE0728FC6F9B0773ADB065089AA898` |

**Drift warning:** Side `runtime/sidecar/store.py` was measured earlier this session as 156868 bytes / `2D046445A3DB7B2E39B15FDC5991F8163237CD41FCE71C2649E8BC2F2945E16B`, and later as 157671 bytes / `A4C8DE988B434182B1DB4339D2DD350685CD0465078473B75CD980A02DEA5166`. **The side tree is a moving target and is actively changing.** Any side-derived code must be re-hashed immediately before integration.

## 7. Environment

- Python 3.13
- Missing optional dependencies: `matplotlib`, `langgraph.checkpoint.sqlite`, `platformdirs`, `reportlab`
- Tests executed only in isolated temp mirrors; original DBs and user data were not modified

## 8. Baseline Conclusions

| Check | Verdict |
|---|---|
| Git baseline frozen and consistent | **PASS** |
| RC1 ancestor intact on both lines | **PASS** |
| Main line is sole product line | **PASS** |
| Schema versions identified (main v22, side v23) | **PASS** |
| ReleaseService preserved on main | **PASS** |
| ReleaseService absent on side | **CONFIRMED** (side is experimental) |
| `AgentRuntime` wired into production | **FAIL** — not wired on either line |
| DSH real ACP integration | **FAIL** — side uses subprocess JSONL, no ACP |
| OpenHands checkpoint recovery | **PARTIAL** — side has it, main does not |
| Durable task engine on main | **NOT IMPLEMENTED** — no `durable.py` |
| Test baseline reproducible | **PARTIAL** — depends on optional deps and mirror completeness |

# RC11.1 — 迁移证据与数据库对象差异

> **类型**：迁移实证证据（对象差异、SQL、快照、SHA256）
> **执行日期**：2026-11-30
> **边界**：所有迁移演练在 `E:\ResearchForge\.work\rc11\` 隔离副本进行；生产数据库未修改

## 1. 主线 vs 侧线 Schema 基线

| 项目 | 主线 `E:\ResearchForge` | 侧线 `E:\ResearchForge-V2-SideLine` |
| --- | --- | --- |
| `SCHEMA_VERSION` | 23 | 23 |
| `runtime/harness/durable.py` | 存在（sha256 `9af67bcf...`） | 存在（**逐字节一致**） |
| `_apply_v23_durable_schema` / `_apply_v23_hardening` | 主线已含全部 P3.1 加固 | 侧线加固方法 |
| RC10 方法（`restore_from` 等 8 个） | **完整保留** | **缺失** |
| `runtime/adapters/dsh/acp_adapter.py` | 存在（主线契约） | 缺失 |
| `runtime/adapters/openhands/agent_runtime.py` | 存在（主线契约） | 缺失 |
| `runtime/adapters/dsh/runtime_adapter.py`（V2-P2） | 缺失 | 存在 |
| `runtime/harness/runtime_factory.py`（V2-P2） | 缺失 | 存在 |

**关键结论**：主线在 durable 能力上**已收敛**，侧线的 V2-P2 适配器为**不兼容契约，不移植**。

## 2. v22 → v23 迁移 SQL（增量、幂等）

主线 `store.py` 的 v23 迁移为**纯增量**（`CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS` / 受守卫的列添加），核心对象：

**新增表（durable）**：
- `task_checkpoints`（`checkpoint_id` PK、`UNIQUE(task_id, version)`）
- `task_idempotency`（`UNIQUE(project_id, idempotency_key)`）
- `tool_invocations`
- `external_effects`
- `event_heads`
- `schema_migration_meta`

**事件/任务列（受守卫添加，`_ensure_durable_columns` / `_HARDENING_COLUMNS`）**：
- `tasks`：`durable_state`、`fencing_token`、`checkpoint_id`、`attempt` 等
- `events`：`event_id`、`prev_hash`、`content_hash`、`seq`

**唯一索引（事件不可变核心）**：
```sql
DROP INDEX IF EXISTS idx_events_task_seq;
CREATE UNIQUE INDEX idx_events_task_seq ON events(task_id, seq);
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_event_id ON events(event_id) WHERE event_id IS NOT NULL;
```

**不可变触发器（6 个）**：
```sql
CREATE TRIGGER IF NOT EXISTS events_no_update              BEFORE UPDATE ON events ... RAISE(ABORT,'EVENT_IMMUTABLE');
CREATE TRIGGER IF NOT EXISTS events_no_delete              BEFORE DELETE ON events ... RAISE(ABORT,'EVENT_IMMUTABLE');
CREATE TRIGGER IF NOT EXISTS tool_invocations_no_delete    BEFORE DELETE ON tool_invocations ... RAISE(ABORT,'TOOL_INVOCATION_IMMUTABLE');
CREATE TRIGGER IF NOT EXISTS tool_invocations_no_reclassify BEFORE UPDATE OF status ON tool_invocations ... RAISE(ABORT,'TOOL_INVOCATION_IMMUTABLE');
CREATE TRIGGER IF NOT EXISTS external_effects_no_delete    BEFORE DELETE ON external_effects ... RAISE(ABORT,'EFFECT_IMMUTABLE');
CREATE TRIGGER IF NOT EXISTS external_effects_no_reclassify BEFORE UPDATE OF status ON external_effects ... RAISE(ABORT,'EFFECT_IMMUTABLE');
```

触发器在 **hash 链回填之后** 创建，确保回填本身不触发刚武装的守卫。全部 `IF NOT EXISTS`，可重复执行。

## 3. 迁移对象差异（演练实测）

### 3.1 本地开发态副本（v22 → v23，12/12 PASS）

| 对象 | v22 | v23 |
| --- | --- | --- |
| 表 | 51 | 57 |
| 索引 | 89 | 103 |
| 触发器 | 0 | 6 |

- 行数前后全等：`projects=3, tasks=30, events=2053, backup_runs=0`。
- `idx_events_task_seq` 实测为 UNIQUE（`CREATE UNIQUE INDEX ... ON events(task_id, seq)`）。
- `integrity_check`：迁移前 `ok`，迁移后 `ok`。
- `backup_runs` 保留（v22 已存在，v23 未动）。
- 迁移耗时：0.196s；文件大小记录：`2498560 -> 2498560 bytes`。
- 回滚：独立副本回滚至 v22 成功。

### 3.2 合成规模演练（23/23 PASS）

| 对象 | v22 | v23 |
| --- | --- | --- |
| 表 | 51 | 57 |
| 索引 | 89 | 103 |
| 触发器 | 0 | 6 |

- 行数：`projects=2000, tasks=20000, runs=20000, events=100000, backup_runs=1, thesis_chapters=500`，前后全等。
- **零对象缺失**（`missing_after_upgrade: []`）。
- 变化对象：`index:idx_events_task_seq`、`table:events`、`table:tasks`（均为预期的增量）。
- 迁移耗时：2.16s。
- 回滚 / 重复迁移 / 中途故障回滚：均验证可靠。

## 4. Preflight 证据（RC11.1-B）

- 干净 v23 库：`finding_count = 0`，`clean = true`。
- 注入脏数据 v23 库：`finding_count = 12`，逐项命中：
  - `duplicate_task_seq`、`empty_event_id`、`illegal_event_seq`、`event_seq_gap`
  - `event_hash_mismatch`、`checkpoint_unknown_task`、`checkpoint_broken_event_seq`、`checkpoint_digest_mismatch`
  - `effect_invalid_status`、`effect_dangling_invocation`、`effect_unknown_without_evidence`、`effect_resolved_without_reconciliation_time`

预检为**只读**，发现异常**停止迁移**，通过后生成快照与整库 `sha256`。

## 5. 关键文件 SHA256（RC11.1 时点）

| 文件 | 主线 sha256 |
| --- | --- |
| `runtime/sidecar/store.py` | `bea0014fe364e3aa31aa87993aff1099f9b2cb0af444d3423d3c5275f3ac8fea` |
| `runtime/harness/durable.py` | `9af67bcf1087f477aabbdcbffc6abe2ec76c9ad314df9e47a4fc5dab6a6066fb` |
| `runtime/harness/runtime_adapter.py` | `7bcabde2debcbc25eb82284fa0cf356948dfec5029d219756ab7ec269b6a681e` |
| `runtime/harness/agent_runner.py` | `0725eee507f395afec392534b857b6da8a7d77a3f7669896d1e81806c870af20` |
| `runtime/adapters/openhands/agent_runtime.py` | `aa8b78071debc674ece309f358e017da38f255045a7ce6812f90208126d6af31` |
| `runtime/adapters/openhands/adapter.py` | `6bce279b919f7377a65a07f108d272a8e205be46137626a07de986f04782e042` |
| `runtime/adapters/dsh/acp_adapter.py` | `42f9b049a0ce4abe481ee4d570e24b52104e9b2d0d95d42e04323cf0518be694` |
| `runtime/ops/preflight.py` | `4c69b99e8d6c5a890c8d39c4ee4889fd0cc5908dce5f182eb9fa40b19af95a3c` |
| `tests/unit/test_preflight_durable.py` | `94aecfc1083a4c46541c71fce8a007ca14ec399543036ea3477be2426873f464` |
| `tests/unit/test_release_ops.py` | `70b6cc45f77543006713a79e92816ed0679551e13977603ca30df4152dc013f2` |
| `tests/integration/test_release_ops_routes.py` | `ca916dc20da6fdc6b5751f6a769ccd3cc9577055f1c135c248dcf8e4a8a27f77` |
| `tests/integration/test_rc11_5_runtime_recovery.py` | `b6fced8ae45d8e9b12d5135d3699fd79faeff79ec10a499f0373411a852e0735` |
| `tests/integration/test_rc11_4_durable_integration.py` | `b0ab74779d395041c6303fc0a46f3e47043fbbcc6ac6d3e85b00c012cc9892f5` |

侧线独有（**不移植**，V2-P2 契约）：

| 文件 | 侧线 sha256 |
| --- | --- |
| `runtime/adapters/dsh/runtime_adapter.py` | `e57ac9103e892bf0ab202f744cc1ca9be4b1954b0bff96aae3cd804bf8bbcca4` |
| `runtime/adapters/openhands/runtime_adapter.py` | `62ee11389eda4436fe66b762d54a2382f4db8a3a4275aa65b3310f92fd9aa76a` |
| `runtime/harness/runtime_factory.py` | `2043f2e6cf8397a67913e74b1c2030d979758b49a2bf58fc5ef6aa2e5d0d3c88` |

## 6. 证据文件索引

- 探针与日志：`.work\rc11\probe\`（`rc11_1_evidence.txt`、`compare_triggers.py`、`int_rc11.log`、`int_loop.py`）
- 迁移演练：`.work\rc11\localdev_drill\summary.json`、`.work\rc11\drill\drill_summary.json`
- 预检报告：`.work\rc11\preflight_reports\{clean,dirty}_v22/v23.json`

## 7. 结论

迁移为**纯增量、幂等、可回滚**，对象差异符合预期（新增 durable 表/列/索引/触发器，无既有对象丢失）。主线已收敛 Durable 能力，源码层面无需从侧线移植。生产规模演练因缺少授权备份标记 BLOCKED，待补做。

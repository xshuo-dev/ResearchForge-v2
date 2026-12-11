# ResearchForge — Schema Compatibility Audit

- **审计日期**：2026-11-27
- **审计模式**：READ-ONLY；数据库探针全部使用 `%TEMP%` 新库
- **主线**：`SCHEMA_VERSION = 22`（`runtime/sidecar/store.py:64`）
- **侧线当前**：`SCHEMA_VERSION = 23`（`runtime/sidecar/store.py:73`）
- **总体判定**：`PARTIAL`

> **测试后漂移**：`runtime/sidecar/store.py` 在测试快照后未变化
> （`F2E1A58E...0F3EA`），`tests/integration/test_durable_migration.py` 也未变化
> （`930BB2F7...581AD`）。因此本报告的 Schema 与迁移探针仍对当前侧线 store 有效。

## 1. 结论摘要

1. 用户任务书中“主线 v22 / 侧线 v21”的比较已过时：侧线当前实际是 **v23**。
2. 主线 v22 是 RC10：`backup_runs`。
3. 侧线历史 v22 是 V2-P3：durable 表；与主线 v22 **撞号但语义不同**。
4. 侧线当前 v23 是收敛迁移：在主 v22 基础上增加 durable 表，并补 `backup_runs`。
5. 临时库验证显示：主 v22 → 侧 v23 迁移成功，旧 project/task/event 保留，重复迁移幂等，回滚后数据保留。
6. 但**主线 v22 不能打开侧线 v23**：会报 `schema 23 is newer than this build (22)`。这不是合并错误，是版本升级顺序问题。
7. 侧线 v23 只补了 `backup_runs` 表；没有主线 `ReleaseService`、`restore_from`、`table_names`、`row_count`、`record_backup_run`、`list_backup_runs`、`llm_call_stats` 与 release 路由。
8. **绝不能整文件复制侧线 `store.py` 或 `server.py` 覆盖主线。**

## 2. 当前表结构差异

探针使用：

- 主线镜像：`C:\Users\<user>\AppData\Local\Temp\rf_main_complete_e4e68d14`
- 侧线镜像：`C:\Users\<user>\AppData\Local\Temp\rf_side_final_fab67008`

主 v22 表数：50；侧 v23 表数：56。

侧线只新增、未删除主线表：

```text
event_heads
external_effects
schema_migration_meta
task_checkpoints
task_idempotency
tool_invocations
```

`tasks` 仅侧线新增列：

```text
attempt_count
checkpoint_id
durable_state
fencing_token
idempotency_key
lease_expires_at
lease_owner
next_retry_at
```

`events` 仅侧线新增列：

```text
content_hash
event_id
prev_hash
```

`backup_runs` 列集合与类型在两棵树中一致；侧线并没有把主线的 release 业务方法一并带过来。

## 3. 迁移序列

### 3.1 共同前缀

主线和侧线的 migration 1–21 内容一致。以当前文件提取的 1–21 迁移块 SHA-256：

```text
CCED1EED2BBE17946D3B46B5B9589D824703457B85121C0DC66B320729543B76
```

这说明 Evidence Graph、文献、RC9 项目等历史迁移没有被侧线重写。

### 3.2 主线 v22

`runtime/sidecar/store.py:961-989`：

```text
CREATE TABLE backup_runs (...)
CREATE INDEX idx_backup_runs_created
CREATE INDEX idx_backup_runs_status
```

回滚会删除 `backup_runs`。

### 3.3 侧线历史 v22

侧线历史 v22 新增：

```text
task_checkpoints
task_idempotency
tool_invocations
external_effects
```

并给 `tasks` 增加 durable 列。

这与主线 v22 的 `backup_runs` 是**同版本号、不同 schema**。

### 3.4 侧线当前 v23

侧线 `v23`：

- 创建 `backup_runs`（仅当不存在）；
- 创建 P3 四张表；
- 补齐 durable task 列；
- 增加 `event_heads`、`schema_migration_meta`；
- 增加事件 hash 链、索引和不可变触发器；
- `MIGRATIONS[23]["down"] = []`；
- 回滚实际由 `_drop_v23_schema()` 处理，
  通过 `schema_migration_meta.v23.p3_preexisting` 判断 P3 表是否属于侧线 v22 基线。

## 4. 真实数据库探针

探针路径：`C:\Users\<user>\AppData\Local\Temp\rf_schema_final_e57eea16`

### 4.1 主 v22 创建 + 种子数据

```json
{"schema":22,"constant":22,"backup_runs":true,"durable":false,
 "project_id":"prj_5d113c4f4f07","task_id":"task_533764633c9f",
 "task_count":1,"event_count":1}
```

判定：`PASS`。主 v22 有 `backup_runs`，无 P3 表。

### 4.2 侧 v23 打开主 v22

```json
{"schema":23,"constant":23,"backup_runs":true,"durable":true,
 "projects":1,"tasks":1,"events":1,
 "task_row":{"task_id":"task_533764633c9f","title":"seed task",
             "state":"created","durable_state":null},
 "event_row":{"task_id":"task_533764633c9f","type":"task.created",
              "payload":"{\"seed\": true}"}}
second_migrate 23
```

判定：`PASS`。迁移成功；旧 project/task/event 保留；重复迁移幂等。

### 4.3 主 v22 反向打开侧 v23

```json
{"opened":false,"error_type":"StoreError",
 "error":"schema 23 is newer than this build (22)"}
```

判定：`EXPECTED FAIL`。合并前必须先升级主线代码，不能让旧主线直接读取 v23 数据库。

### 4.4 v23 → v22 → v23 回滚与重放

```json
{"schema":22,"backup_runs":true,"durable":false,"tasks":1,"events":1}
{"schema":23,"tasks":1,"events":1,"integrity":"ok"}
```

判定：`PASS`。

- 主 v22 → 侧 v23 后，v23 回滚会删除本次迁移新增的 P3 列/表；
- `backup_runs` 保留；
- 原有 task/event 行保留；
- 重新迁移成功；
- `PRAGMA integrity_check = ok`。

## 5. 整文件覆盖风险

### 5.1 侧线缺少主线 Release 能力

侧线 `runtime/sidecar/store.py` 不含：

```text
restore_from
table_names
row_count
record_backup_run
list_backup_runs
llm_call_stats
```

侧线 `runtime/ops/release.py` 不存在。
侧线 `runtime/sidecar/server.py` 没有主线 release manifest/health/metrics/preflight/backup/restore 路由。

因此：

```text
COPY side store.py over main  -> 丢失 release 数据库能力
COPY side server.py over main -> 丢失 release HTTP 路由
```

两项均为 **`FAIL`**。

### 5.2 正确迁移方式

必须：

1. 保留主线 `MIGRATIONS[22]` 原样；
2. 主线新增 `MIGRATIONS[23]`，只放 P3 增量和必要的收敛对象；
3. 保留主线 `ReleaseService` 以及 `store.py` 的 release 方法；
4. 仅搬运侧线 `durable.py` 和迁移 helper 的相关逻辑；
5. 对主 v22 → v23、v23 → v22、v22 → v23 → v22 → v23 做真实库测试；
6. 对 `backup_runs`、`projects/tasks/events`、Evidence Graph 和 ReleaseService 做回归；
7. 禁止把侧线 v22 的迁移编号当成主线 v22。

## 6. 数据兼容性矩阵

| 项 | 判定 | 证据 |
| --- | --- | --- |
| 迁移 1–21 一致 | `PASS` | 块 SHA-256 相同 |
| 主 v22 表与数据可读 | `PASS` | 临时库种子数据 |
| 侧 v23 可迁移主 v22 | `PASS` | project/task/event 保留 |
| 侧 v23 重复迁移幂等 | `PASS` | 第二次 `migrate()` 返回 23 |
| v23 回滚保留旧数据 | `PASS` | task/event 仍为 1 |
| v23 重放完整性 | `PASS` | `integrity_check=ok` |
| 主 v22 反向打开 v23 | `EXPECTED FAIL` | 版本检查拒绝 |
| 侧线 release 能力 | `FAIL` | 缺少 ReleaseService 与路由 |
| 整文件覆盖安全 | `FAIL` | 会丢主线能力 |
| 侧线当前全量回归 | `FAIL` | 26 failed / 392 passed |

## 7. 风险

| 风险 | 等级 | 说明 |
| --- | --- | --- |
| 同号不同义 | 高 | 主 v22 `backup_runs` vs 侧 v22 durable |
| 迁移回滚标记丢失 | 中 | `p3_preexisting` 缺失时默认保守保留，需覆盖测试 |
| Release 能力回退 | 高 | 侧线没有对应 Python/路由实现 |
| 触发器不可变性冲突 | 中 | v23 安装 `events_no_update/delete`，迁移或测试清理需显式处理 |
| 侧线持续变更 | 高 | 测试快照与 live 可能不同；合并前必须重新冻结 |

**Schema 总判定：`PARTIAL`。收敛方向合理，但尚未形成可合入的主线迁移与 Release 回归闭环。**

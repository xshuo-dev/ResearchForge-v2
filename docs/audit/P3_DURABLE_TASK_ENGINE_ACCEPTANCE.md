# P3 — Durable Task Engine 验收报告

> 归属：`docs/audit/` · 阶段：V2 P3 · 日期：2026-11-27
> 工作区：`E:\ResearchForge-V2-SideLine`（侧线，**未合入主线**）
> 前置：P2 Runtime Adapter = PASS（离线契约）；P1 DSH Probe = PASS（历史报告）
> 结论有效期：仅覆盖本报告列出的离线测试与本地故障注入。

## 1. 结论

**P3 判定：PASS（离线 + 本地故障注入）；DSH 真实模型执行：NOT VERIFIED。**

| 范围 | 判定 | 说明 |
| --- | --- | --- |
| P3.1 状态机 | **PASS** | 9 态、合法/非法迁移、终态不可逆、`INTERRUPTED` 恢复入口 |
| P3.2 Checkpoint | **PASS** | 版本、哈希、损坏隔离、事件序列关联、敏感键脱敏、恢复点 |
| P3.3 幂等 | **PASS** | Task Key、Tool 去重、外部效果状态与对账；未宣称 Exactly-once |
| P3.4 恢复 | **PASS** | 租约、stale、崩溃恢复、真实子进程 `os._exit`、失败隔离 |
| P3.5 事件回放 | **PASS** | 单调序号、缺口/重复检测、Checkpoint 后回放、状态重建 |
| P3.6 双 Runtime | **PASS（离线）** | OpenHands 真实适配器 + 桩 Runner；DSH 真实适配器 + 假进程 |
| DSH 真实模型执行 | **NOT VERIFIED** | 本轮未发起真实 provider 调用，不记 PASS |
| 生产默认 Runtime 切换 | **NOT VERIFIED / 未授权** | 默认仍为 OpenHands；未合并主线 |

> **PASS 的含义**：P3 引擎达到进入人工验收的条件，不表示允许直接合入主线或替换生产 Runtime。
> 合入前必须处理 §9 的 v22/v23 撞号与 P4 接线问题。

## 2. 执行前保护核对

| 检查 | 实际值 | 结果 |
| --- | --- | --- |
| Git 分支 | `fix/thesis-workspace-delivery-rc1` | 保留，未切换 |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` | 未 commit / 未 reset / 未 rebase |
| P3 前 schema | `21` | 符合任务书 |
| P2 验收报告 | `docs/audit/P2_RUNTIME_ADAPTER_ACCEPTANCE.md` 存在 | PASS |
| P2 64 项专项测试 | 本轮复现 **64 passed** | PASS |
| 既有未提交修改/未跟踪文件 | 全部保留 | 未执行 `git clean`、未覆盖业务文件 |
| 主线 `E:\ResearchForge` | 未修改业务代码 | 仅最终复制验收报告 |

执行沙箱无法在侧线目录创建测试临时目录，测试在可写镜像
`E:\ResearchForge\.work\p2tests` 运行；`PYTHONPATH` 指向侧线源码，被测代码确为侧线版本。

侧线为**部分检出**：业务目录仅落地 `docs/packages/runtime/scripts/tests/tools`（另有根级配置文件），
`apps/`、`deploy/` 等目录从未复制到该工作区。因此 `git status` 中约 2,504 条 `D`
是检出形态造成的既有差异，**不是 P3 删除**；P3 未删除任何文件，也未执行 `git clean`。

## 3. 状态机

完整图与转换表见 `docs/architecture/v2/DURABLE_TASK_ENGINE.md` §3。核心不变量：

- 状态：`PENDING/QUEUED/RUNNING/CHECKPOINTED/RETRY_WAIT/SUCCEEDED/FAILED/CANCELLED/INTERRUPTED`。
- 终态：仅 `SUCCEEDED/FAILED/CANCELLED`。
- `INTERRUPTED` **不是终态**：它是崩溃后的恢复入口，可经 `resume()` 进入 `QUEUED`。
- `RUNNING/CHECKPOINTED` 自环用于幂等心跳/重复检查点。
- 状态、legacy `tasks.state`、审计事件在同一 `BEGIN IMMEDIATE` 事务内提交。

证据：

- `tests/unit/test_durable_state_machine.py` 遍历 **9×9 全部状态对**；
- 非法对抛出 `IllegalDurableTransition`，合法对同步 legacy 状态；
- 并发 `SUCCEEDED` vs `FAILED` 仅一个赢家。

## 4. 实体与数据库

| 实体 | 实现 |
| --- | --- |
| Task | 现有 `tasks` + `durable_state/checkpoint_id/attempt_count/lease_*` |
| Run | 现有 `runs`，每次执行/恢复产生新 `attempt` |
| Attempt | `runs.attempt` + `tasks.attempt_count`，不新增表 |
| Checkpoint | 新表 `task_checkpoints`，`UNIQUE(task_id, version)` |
| Event | 现有 `events`，引擎在状态事务内分配 `seq` |
| Task Idempotency | 新表 `task_idempotency`，`(project_id, key)` PK |
| Tool Invocation | 新表 `tool_invocations`，`(task_id, attempt, tool, args_hash)` UNIQUE |
| External Effect | 新表 `external_effects`，`(task_id, effect_key)` UNIQUE |

迁移为 **v21 → v22 纯增量**：

- 新增表使用 `CREATE TABLE IF NOT EXISTS`；新增列全部为可空或带默认值；
- `tasks` 旧行、旧事件、旧外键关系不变；
- 已实际执行 `v21 → v22 → v21 → v22`，旧任务与事件保留，重复迁移幂等；
- `_ensure_durable_columns()` 通过 `PRAGMA table_info` 防重复列。

**合入警告**：主线当前已是 v22。侧线 v22 与主线撞号，合入时必须重编号为 **v23**，
只搬运 SQL/列 helper，**禁止整文件覆盖**主线 `store.py`。

## 5. Checkpoint 与幂等实现

### 5.1 Checkpoint

- `write_checkpoint()` 在同事务写 checkpoint 行、更新 Task、追加 `task.checkpointed`。
- `event_seq` 必须落在已有事件范围内；`attempt` 不允许回退。
- `sha256` 覆盖任务、Run、Attempt、版本、事件序号、状态与规范化 payload。
- 读取 `latest_checkpoint()` 时逐条验哈希；损坏行置 `valid=0` 并写隔离审计，不作为恢复点。
- 64 KiB 上限；超限拒绝，不截断。
- 敏感键名替换 `[redacted]`；`prompt_tokens` 等计量字段不受影响。

### 5.2 幂等边界

| 对象 | 保证 |
| --- | --- |
| Task 登记 | 同 Key 同 Request 返回原 Task；不同 Request → `IDEMPOTENCY_CONFLICT` |
| Tool | `pending/unknown` 不重放；`failed` 可重试；`succeeded` 不可改写 |
| External Effect | 首次写入生效；`committed` 不可回退；`pending` 崩溃后转 `unknown` |
| 本地事务 | 状态 + 事件原子提交，失败一起回滚 |
| 外部 API | **不保证 Exactly-once**；只保证记录、去重、未知态隔离与对账入口 |

`reconcile_tool()` 与 `reconcile_effect()` 需要外部证据；未知结果不会被自动猜测为成功。

## 6. 恢复与并发

- 租约：`acquire/heartbeat/release`，`BEGIN IMMEDIATE` 下两个 Worker 仅一个获得锁。
- stale：有租约看 `lease_expires_at`；无租约看 `updated_at + stale_after_s`。
- `recover()` 对每个 Task 独立事务：pending 工具/效果转 unknown、live Run 转 interrupted、
  Task 转 INTERRUPTED、清租约并写事件。
- 单个 Task 恢复失败只记录该行 `ok=false`，不阻断其他 Task。
- `resume()` 获取租约、进入 QUEUED、返回最近有效 checkpoint 与事件尾；**不自动执行**。
- 迁移前的 legacy live task（`durable_state IS NULL`）也纳入恢复扫描。

## 7. 事件回放

- 引擎事件在 Task 内单调递增；状态更新与事件同事务。
- `verify_event_integrity()` 检测 1..max 的缺口与跨 Run 重复 `seq`。
- `rebuild_state()` 从最近有效 Checkpoint 开始，只回放其后事件；也可按指定 `after_seq`
  重建历史状态。
- `verify_state_consistency()` 将记录状态与重建状态逐值比较；手工篡改会被检出。
- `append_events()` 的 `(task_id, run_id, seq)` 重复写入保持幂等，不增加行数。

## 8. 测试证据

### 8.1 P3 专项

```text
pytest tests/unit/test_durable_state_machine.py \
       tests/unit/test_durable_checkpoint.py \
       tests/unit/test_durable_idempotency.py \
       tests/unit/test_durable_recovery.py \
       tests/unit/test_durable_replay.py \
       tests/integration/test_durable_runtime_integration.py \
       tests/integration/test_durable_migration.py -q

=> 54 passed in 6.70s
```

细分：

- 44 个单元测试：状态矩阵、事务回滚、Checkpoint、损坏、脱敏、幂等、租约、恢复、回放。
- 8 个双 Runtime 集成测试：OpenHands 正常/检查点/中断恢复/失败重试；DSH 离线契约/
  进程异常/中断恢复/双 Runtime 隔离；真实子进程 `os._exit(17)` 崩溃恢复。
- 2 个迁移测试：v21↔v22、旧数据保留、P2 接口兼容。

### 8.2 回归

```text
P2 64 项：
pytest tests/unit/test_runtime_contract_shared.py \
       tests/unit/test_runtime_adapter.py \
       tests/unit/test_dsh_runtime_adapter.py -q
=> 64 passed in 15.66s

全量 unit：
pytest tests/unit -q
=> 397 passed, 13 failed, 1 skipped in 62.87s

既有恢复/流集成：
pytest tests/integration/test_recovery_and_stream.py -q
=> 5 passed in 3.19s
```

13 个失败全部位于 `tests/unit/test_rc5_harness_reliability.py`，与 P2 报告的既有基线一致；
P3 未新增失败。首次运行恢复集成时因镜像缺少 `workspaces/` 目录出现 3 个环境失败，
补建目录后 **5 passed**，不是代码回归。

### 8.3 崩溃故障注入细节

`test_cross_process_abnormal_exit_is_recovered_without_tool_replay`：

1. 子进程创建 Task、Run、Checkpoint，登记一个 `pending` 工具调用与外部效果；
2. 子进程执行 `os._exit(17)`，不写终态、不清理租约；
3. 父进程重新打开同一 SQLite，读到 `CHECKPOINTED`；
4. 租约过期后 `recover(force=False)` 将 Task/Run 置 `INTERRUPTED`，工具/效果置 `unknown`；
5. 再次 `begin_tool()` 返回 `execute=False`；`resume()` 保留 Checkpoint 并进入 `QUEUED`。

这验证了“进程重启不能直接重放未完成工具调用”的核心要求。

## 9. 风险与合入注意

| ID | 风险 | 等级 | 影响 | 应对 |
| --- | --- | --- | --- | --- |
| R-P3-01 | 侧线 v22 与主线 v22 撞号 | **高** | 合并可回退/覆盖主线迁移 | 合入时重编号 v23；只搬补丁；禁止整文件覆盖 |
| R-P3-02 | 适配器自动接线尚未实现 | **高** | 只改 legacy state 会造成 durable 漂移 | P4/P5 统一经引擎 transition；加一致性检查 |
| R-P3-03 | 外部 API 副作用非 Exactly-once | **高** | 重试可能重复发送 | pending/unknown 默认拒绝；先对账再重试 |
| R-P3-04 | 当前租约仅单机 SQLite | 中 | 多主机并发执行 | 当前保持单机；跨主机另设协调层 |
| R-P3-05 | DSH 真实模型执行未验证 | 中 | 误判 DSH 生产可用 | 保持 EXPERIMENTAL；不设默认；补真实调用 |
| R-P3-06 | 敏感字段检测为键名白名单/后缀 | 中 | 非标准键名可能漏脱敏 | 调用方不得存凭据；P8 安全复测 |
| R-P3-07 | 未做长时性能/容量基线 | 低 | 大事件量下延迟未知 | P8 压测；当前仅记录测试耗时 |
| R-P3-08 | RC5 既有 13 项失败 | 中 | 干扰回归判断 | 单独排期，不计入 P3 |

## 10. 回滚方案

1. 在侧线执行 `Store.migrate(to=21)`，删除 v22 表与新增列；旧任务/事件保留。
2. 删除 `runtime/harness/durable.py`。
3. 删除 `tests/unit/test_durable_*.py`、`tests/integration/test_durable_*.py`、`tests/unit/conftest.py`
   （若其中仅含 P3 fixture）。
4. 回退 `docs/architecture/v2/` 与 `docs/audit/P3_...` 文档。
5. 默认 Runtime 未改变，回滚后现有 OpenHands/RC9 路径不受影响。

已在测试中验证回滚迁移不丢旧任务/事件；生产回滚仍需负责人批准并先备份。

## 11. 最终建议

- P3 可以进入**人工验收**，但**不自动启动 P4**。
- 人工验收通过后，下一步应先做“适配器 → 引擎”接线设计（P4/P5 边界），不要把 P3
  直接合入主线生产路径。
- 合入主线必须以 v23 迁移 + 小补丁方式；不得整文件覆盖侧线/主线 `store.py`。

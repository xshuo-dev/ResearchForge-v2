# RC11.2 — 阶段 0 基线一致性核验

> **类型**：基线重新核验
> **执行日期**：2026-11-30
> **工作目录**：`E:\ResearchForge`（分支 `fix/thesis-workspace-delivery-rc1`，HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`）
> **结论**：**PASS（存在命名/版本不一致，已厘清；SCHEMA_VERSION 期间发生并发前移 v23→v24，已据实记录）**

## 1. Git 基线

| 项 | 值 |
| --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| 已修改 tracked 文件 | 22 个（含 `store.py`、`agent_runner.py` 等既有 RC10/v23 工作） |
| 未跟踪文件 | 大量（RC1–RC11 交付物、侧线无关文件） |

未执行 `reset` / `clean` / `rebase` / 强制 checkout，未创建 Commit。

## 2. RC11.1 与 RC11.6 报告清单

**RC11.1**（本系列此前交付）：
- `RC11_1_FINAL_ACCEPTANCE.md`、`RC11_1_MERGE_IMPLEMENTATION.md`、`RC11_1_MIGRATION_EVIDENCE.md`、`RC11_1_REGRESSION_RESULTS.md`、`RC11_1_RELEASESERVICE_PRESERVATION.md`
- 另有前置：`RC11_1_TEST_BASELINE.md`、`RC11_1_TEST_ENVIRONMENT.md`

**RC11.6**（此前交付，主集成）：
- `RC11_6_MAINLINE_INTEGRATION_REPORT.md`、`RC11_6_PATCH_MANIFEST.md`、`RC11_6_ROLLBACK_PLAN.md`

**RC11.2 命名冲突（重要）**：
- 存在既有 `RC11_2_PRODUCTION_RUNTIME_INTEGRATION.md`，其内容是**早期、不同主题**的 RC11.2（AgentRuntime 统一入口集成，2026-11-28 执行），**与本任务的 RC11.2（Runtime Recovery & Integration Stability Closure）主题不同**。
- **处理**：不覆盖该既有文件；本任务的 RC11.2 交付使用新文件名（`RC11_2_OPENHANDS_RECOVERY.md`、`RC11_2_DSH_ACP_RECOVERY.md`、`RC11_2_INTEGRATION_STABILITY.md`、`RC11_2_MIGRATION_DRILL_READINESS.md`、`RC11_2_*` 等），避免与既有 RC11.2 冲突。

## 3. 代码事实核验

| 核验项 | 当前实际值 | 结论 |
| --- | --- | --- |
| `SCHEMA_VERSION` | **24**（RC11.1 时为 23） | **期间并发前移**（v24 新增 project 管理列、`project_memories`、`project_risks`、DAG 字段） |
| `runtime/harness/durable.py` | sha256 `9af67bcf...`，与侧线逐字节一致 | PASS，Durable 引擎未变 |
| RC10 8 个方法 | 全部存在（`restore_from`/`backup_run_id`/`record_backup_run`/`get_backup_run`/`list_backup_runs`/`row_count`/`table_names`/`llm_call_stats`） | PASS，ReleaseService 后端完整 |
| ReleaseService 调用链 | `release.py` 调用全部 8 个方法 | PASS，调用关系完整 |
| Runtime Adapter 契约 | 主线 `runtime_adapter.py`（`start/resume/...` 生产契约） | PASS，主线自有契约 |
| OpenHands 接入 | `runtime/adapters/openhands/agent_runtime.py` 存在 | PASS，生产接入可用 |
| DSH ACP 接入 | `runtime/adapters/dsh/acp_adapter.py` 存在；**sidecar 仅注册 openhands，未注册 DSH** | PASS（存在但非默认、未注册） |
| 默认 Runtime | `RuntimeRegistry(default="openhands")`（`server.py:148`） | PASS，OpenHands 仍为默认 |

## 4. SCHEMA_VERSION 前移说明（v23 → v24）

在 RC11.1 与本次 RC11.2 之间，工作树 `store.py` 被并发修改（`store.py` sha256 `bea0014f...` → `ad130b11...`，修改时间 2026-11-30 13:26），新增 v24 迁移：

- `projects` 增列：`research_questions`、`scope`、`method`、`tags`、`members`、`config`、`goals`
- 新表：`project_memories`、`project_risks`
- `dag_nodes` / `dag_runs` 增列
- 新增索引：`idx_project_memories_project`、`idx_project_risks_project`

**影响**：
1. 直接导致 RC11.1 中硬编码 v23 的测试（`test_rc11_4_durable_integration.py`）失败——已在 RC11.2 Stage C 修复（改为动态 `SCHEMA_VERSION`，保留 P3 语义断言）。
2. v22 数据库上调用 `add_project`（现写入 v24 列）失败——已在 Stage C/D 用 PRAGMA 感知的 v22 播种修复。
3. v24 为**纯增量**（`ALTER TABLE ADD COLUMN` + `CREATE TABLE IF NOT EXISTS`），不影响既有 v23 durable 结构。

**v23 durable 结构完整性已重新核验**：`task_checkpoints`、`task_idempotency`、`tool_invocations`、`external_effects`、`event_heads`、`schema_migration_meta` 及 6 个不可变触发器、`idx_events_task_seq` UNIQUE 全部保留。

## 5. 基线一致性结论

- **命名/版本不一致**：存在，已厘清。既有 `RC11_2_PRODUCTION_RUNTIME_INTEGRATION.md` 为不同主题，本任务不覆盖。
- **执行顺序**：RC11.1（集成实施）→ RC11.2（恢复与稳定性收尾）→ RC11.6（主集成报告），逻辑自洽。
- **代码漂移**：`store.py` v23→v24 并发前移，已据实记录并适配相关测试，**未回退他人工作、未覆盖用户修改**。
- **保护**：HEAD、分支未变，未 commit/merge/push，默认 Runtime 未变，生产数据库未动。

**结论：PASS。** 基线已重新核验，代码事实清楚，命名冲突与版本前移均已明确处理。

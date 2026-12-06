# DURABLE TASK — 持久化任务引擎设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`RUNTIME_ADAPTER_DESIGN.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标

在 L3（编排治理层）建立**持久化、可恢复、可审计**的任务执行引擎，承载科研任务从创建到交付的完整生命周期。

**核心原则**：**复用并强化，不重建**。现有 `runtime/supervisor/state.py` 的状态机与 `tasks`/`runs`/`events` 表
已是该引擎的实现主体，本设计在其上做**增量扩展**，不新起一套并行任务体系。

## 2. 现状基线（代码证据）

| 能力 | 现有实现 | 证据 |
| --- | --- | --- |
| 任务状态机 | `TaskState`（10 态）+ `TERMINAL_STATES` + `ALLOWED` 迁移表 + `IllegalTransition` | `runtime/supervisor/state.py` |
| 现有状态 | `PENDING/RUNNING/WAITING_APPROVAL/PAUSED/CANCELLED/FAILED_CANCELLATION/COMPLETED/FAILED/INTERRUPTED` | `runtime/supervisor/state.py:43-60` |
| 任务表 | `tasks(task_id, project_id, title, state, kind, created_at, updated_at, cancel_reason, error)` | `runtime/sidecar/store.py` |
| 运行记录 | `runs(run_id, task_id, attempt, command, cwd, state, started_at, finished_at, exit_code, pid, error)`，`UNIQUE(task_id, attempt)` | `runtime/sidecar/store.py` |
| 事件流 | `events(task_id, run_id, seq, at, type, payload, raw_event_type)`，主键 `(task_id, run_id, seq)`，索引 `idx_events_task_seq` | `runtime/sidecar/store.py` |
| 审批 | `approvals` 表 | `runtime/sidecar/store.py` |
| DAG 运行 | `dag_runs` / `dag_nodes`（索引 `idx_dag_nodes_dag`） | `runtime/sidecar/store.py` |
| 工作流运行 | `workflow_runs` / `workflow_steps` / `workflow_approvals` | `runtime/sidecar/store.py` |

**判定**：任务生命周期的**持久化、状态机、事件流、审批**四要素已存在且可用。本设计是**扩展**，不是重建。

## 3. 目标状态模型

设计态（面向科研任务）与现有态的**映射**，避免双轨：

| 设计态 | 映射到现有 `TaskState` | 说明 |
| --- | --- | --- |
| `CREATED` | `PENDING` | 任务已登记，未调度 |
| `PLANNING` | `PENDING`（子态） | 规划中，属 PENDING 的细化，不新增顶层态 |
| `WAITING_APPROVAL` | `WAITING_APPROVAL` | 完全一致 |
| `QUEUED` | `PENDING`（子态） | 排队中，细化 |
| `RUNNING` | `RUNNING` | 完全一致 |
| `PAUSED` | `PAUSED` | 完全一致 |
| `RETRYING` | `RUNNING` + `retry_count` 递增 | 由 `runs.attempt` 承载重试 |
| `VALIDATING` | `RUNNING`（子态） | 质检/核验中，细化 |
| `COMPLETED` | `COMPLETED` | 完全一致 |
| `FAILED` | `FAILED` | 完全一致 |
| `CANCELLED` | `CANCELLED` / `FAILED_CANCELLATION` | 取消收敛失败单列，保留不删 |

> `INTERRUPTED` 保留为进程死亡后、任务未收敛的兜底态，不映射到成功。

**不变量**：仅 `ALLOWED` 迁移合法；终态（`TERMINAL_STATES`）不可再迁移。沿用 `IllegalTransition` 拦截"点了停止却记录为成功"类缺陷。

## 4. 任务实体字段（扩展 `tasks`，只增不改）

现有 `tasks` 表满足主键与归属，需**增量新增**字段以承载科研语义。**禁止删除/重命名既有列**。

| 字段 | 类型 | 来源 | 说明 |
| --- | --- | --- | --- |
| `task_id` | TEXT PK | 现有 | 不变 |
| `project_id` | TEXT | 现有 | 不变 |
| `parent_task_id` | TEXT NULL | **新增** | 子任务父引用，支撑多 Agent 层级 |
| `task_type` | TEXT | 由 `kind` 扩展 | 复用 `kind` 列语义，值域 `literature/planning/writing/review/analysis/...` |
| `status` | TEXT | 映射 `state` | 保留 `state`，新增同义视图，不双写冲突 |
| `current_stage` | TEXT | **新增** | 对应 `workflow_steps.stage` 的当前阶段 |
| `runtime_id` | TEXT | **新增** | 执行该任务的 Runtime（`openhands`/`dsh`） |
| `runtime_session_id` | TEXT | **新增** | Runtime 会话 ID，用于续跑与隔离 |
| `created_at` / `updated_at` | TEXT | 现有 | 不变 |
| `started_at` | TEXT | 复用 `runs.started_at` | 聚合视图，不冗余存储 |
| `completed_at` | TEXT | **新增** | 完成时间，供审计 |
| `retry_count` | INTEGER | 复用 `runs.attempt` | 聚合计数 |
| `checkpoint` | TEXT JSON | **新增** | 续跑断点（阶段 + 偏移），与 `runtime_session_id` 配合 |
| `result` | TEXT JSON | **新增** | 结构化结果引用（产物 ID 列表） |
| `error` | TEXT | 现有 | 不变 |
| `approval_status` | TEXT | **新增** | `none/required/granted/rejected`，关联 `approvals` |

**迁移方式**：`CREATE TABLE IF NOT EXISTS` 之后追加 `ALTER TABLE tasks ADD COLUMN ...`（幂等、可回滚），
**不修改生产数据**，仅加列。迁移脚本需附**正向 + 回滚**，见 `IMPLEMENTATION_ROADMAP.md`。

## 5. 十项要求落点

| # | 要求 | 落点 |
| --- | --- | --- |
| 1 | 合法迁移 | `runtime/supervisor/state.py` `ALLOWED` + `IllegalTransition`（复用） |
| 2 | 持久化 | `tasks`/`runs`/`events` 表，sidecar 落库（复用） |
| 3 | 唯一性 | `tasks.task_id` 主键；`runs UNIQUE(task_id, attempt)`（复用） |
| 4 | 幂等 | `create_task` 同 ID 返回既有记录；事件按 `(task_id, run_id, seq)` 幂等（复用） |
| 5 | 取消 | `CANCELLED`/`FAILED_CANCELLATION` 状态 + `cancel_reason`（复用 + 收敛校验） |
| 6 | 恢复 | 启动时扫描非终态任务，置 `INTERRUPTED` 或按 checkpoint 续跑（新增巡检） |
| 7 | Checkpoint 续跑 | `checkpoint` + `runtime_session_id` + `resume=True`（新增） |
| 8 | 依赖 | `parent_task_id` + `dag_nodes` 依赖边（复用 DAG） |
| 9 | 日志 | `events` 增量流 + `audit` 表（复用） |
| 10 | 隔离 | `project_id` 归属 + `workspace_policy.py`（复用） |

## 6. 与 Runtime 的边界

- **状态权威在本引擎**：Runtime（OpenHands/DSH）返回的状态是**缓存视图**，落库以本引擎为准。
- Runtime 只负责执行，本引擎负责**登记、调度、持久化、恢复、审计**。
- checkpoint 由本引擎写、Runtime 读，保证续跑语义跨 Runtime 一致。

## 7. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 状态机测试 | `ALLOWED` 全路径 + 非法迁移 | 非法迁移必抛 `IllegalTransition` |
| 幂等测试 | 同 `task_id` 重复创建、事件重复写入 | 无重复记录 |
| 恢复测试 | 杀掉进程后重启 | 非终态任务被识别并可续跑 |
| checkpoint 测试 | 中断后 resume | 从正确阶段续跑，不重放已完成阶段 |
| 取消收敛测试 | cancel 后进程/会话收敛 | 无悬挂，收敛失败记 `FAILED_CANCELLATION` |
| 依赖测试 | 依赖未满足不调度 | 拓扑序正确 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 8. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 扩展列与现有 `kind`/`state` 语义重叠 | 双写冲突 | 明确映射，单一写源（`state`） |
| 迁移破坏现有任务数据 | 生产事故 | 仅 `ADD COLUMN`，附回滚，禁改既有列 |
| checkpoint 语义跨 Runtime 不一致 | 续跑失败 | checkpoint 归本引擎，Runtime 仅执行 |
| 恢复扫描误判 | 任务状态错乱 | 恢复前人工/策略确认，保守置 `INTERRUPTED` |

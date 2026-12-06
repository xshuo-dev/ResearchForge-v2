# RC12 实现说明（IMPLEMENTATION）

本文档记录 RC12 的实际代码实现，所有方法、字段、路由均可在对应文件中复核。

## 1. 修改文件清单

| 文件 | 类型 | 改动 |
| --- | --- | --- |
| `runtime/sidecar/store.py` | 修改 | v24 迁移、RC12 常量、记忆/风险读写、`upsert_dag_node` 补全新字段 |
| `runtime/thesis/project_manager.py` | 新增 | 项目 CRUD/搜索/克隆、记忆、风险、上下文、进度、研究计划、导入导出、快照 |
| `runtime/harness/dag_scheduler.py` | 新增 | 暂停/审批门控、优先级、节点控制字段、`pause/resume/approve_node` |
| `runtime/harness/orchestrator.py` | 新增 | 对话计划扩展研究字段、`confirm_plan` 建项 |
| `runtime/harness/conversation.py` | 新增 | 对话建项落地 |
| `runtime/sidecar/server.py` | 修改 | 项目/记忆/风险/预算/DAG 控制路由 |
| `packages/contracts/ts/types.ts` | 修改 | `ProjectInfo` 扩展 + 新类型 + `TaskPlan` 字段 |
| `packages/contracts/ts/client.ts` | 修改 | RC12 客户端方法 |
| `packages/contracts/python/rf_contracts/__init__.py` | 修改 | 契约同步 |
| `packages/contracts/ts/index.ts` | 修改 | 导出同步 |
| `apps/web/src/live-client.ts` | 新增 | Web HTTP 客户端 RC12 方法 |
| `apps/desktop/src/client.ts` | 修改 | Desktop Tauri 客户端 RC12 方法 |
| `apps/desktop/src-tauri/src/lib.rs` | 修改 | 11 个 Tauri 命令 + 注册 |
| `packages/workbench-ui/src/components/pages/Projects.tsx` | 修改 | 项目页重写（搜索/研究/记忆/风险/预算/文件） |
| `packages/workbench-ui/src/components/pages/ConversationWorkspace.tsx` | 修改 | 计划卡片展示新字段 |
| `packages/workbench-ui/src/styles.css` | 修改 | RC12 样式 |

## 2. 服务层实现（project_manager.py）

### 2.1 项目创建与更新
- `create_project(...)`：写入 `research_questions/scope/method/tags/members/config/goals`，缺失时用默认值。
- `update_project(...)`：对列表字段（`research_questions/tags/members/goals`）做合并写入，标量字段直接更新。
- `search_projects(query, include_archived)`：对 name/scope/method/tags 做不区分大小写匹配。
- `clone_project(source_id, name)`：复制项目记录 + phases/milestones/记忆/风险/集合，生成新 `project_id` 与新 `root`，源项目不受影响。

### 2.2 项目记忆
- `add_memory(project_id, kind, title, body)`：`kind` 必须在 `PROJECT_MEMORY_KINDS` 内（goal / open_question / limitation）。
- `list_memories / get_memory / update_memory`：按 `project_id` 作用域操作。
- `project_context(project_id)`：按 kind 分组返回，**仅本项目**，不跨项目聚合。

### 2.3 项目风险
- `add_risk(project_id, title, detail, severity)`：`severity` ∈ `PROJECT_RISK_SEVERITIES`（low/medium/high/critical）。
- `list_risks(project_id, status)`：可按状态过滤。
- `set_risk_status(project_id, risk_id, status)`：`status` ∈ `PROJECT_RISK_STATUSES`（open/mitigated/accepted/closed）。

### 2.4 进度聚合
- `get_progress(project_id)`：返回 phases、milestones、DAG（runs/nodes）、budget。
- `_budget_stats`：对 `llm_call_log` 做真实 `SUM(input_tokens/output_tokens/actual_cost)`。

### 2.5 研究计划 / 导入导出 / 快照
- `get_research_plan(project_id)`：聚合研究问题、目标、方法、范围与任务规划。
- `export_project / import_project`：项目级数据导出/导入。
- `create/list/restore_snapshot`：版本快照与恢复（`overwrite` 受保护）。

## 3. DAG 工作流实现（dag_scheduler.py）

- `DagNode` 扩展控制字段：`priority / assignee / requires_approval / approval_state / outputs / log_path`。
- 调度循环：
  - **暂停门控**：`dag_runs.paused` 为真时不 dispatch 新节点。
  - **审批门控**：节点 `requires_approval` 且 `approval_state != approved` 时不 dispatch。
  - **优先级排序**：可调度节点按 `priority` 排序后处理。
- `pause(run_id) / resume(run_id)`：运行级暂停/恢复。
- `approve_node(run_id, node_id, approved)`：节点审批，写入 `approval_state`。
- `_node_to_store / _node_summary / _persist_node`：纳入新控制字段，确保持久化。

## 4. 对话建项实现（orchestrator.py / conversation.py）

- 计划结构新增 `goals / researchQuestions / scope / method`。
- 提示词明确禁止模型编造研究字段，缺失时留空。
- `confirm_plan`：创建带完整研究元数据的项目 → 记录 goal/open_question/limitation 记忆 → 生成真实任务。

## 5. API 路由实现（server.py）

- 项目搜索：`GET /projects` 带 `q` / `includeArchived`。
- 克隆：`POST /projects/clone`。
- 上下文：`GET /projects/{id}/context`。
- 记忆：`GET/POST /projects/{id}/memory`、`PUT /projects/{id}/memory/{mid}`。
- 风险：`GET/POST /projects/{id}/risks`、`POST /projects/{id}/risks/{rid}/status`。
- 预算：`GET /projects/{id}/budget`。
- 创建/更新：`POST /projects` 透传 RC12 字段（兼容 camelCase + snake_case）、`PATCH /projects/{id}` 扩展字段。
- DAG：`POST /dag/runs/{id}/pause`、`POST /dag/runs/{id}/resume`、`POST /dag/runs/{id}/nodes/{nid}/approve`、节点 `PATCH`。

## 6. 关键缺陷修复记录

- **`upsert_dag_node` INSERT 列缺失**：RC12.4 新增的 6 个 DAG 节点控制列，原 INSERT 语句未写入，导致新字段无法持久化。已补全 INSERT 的 28 列与对应参数，确保字段真实落库。

## 7. 约束遵守

- 未修改 Provider Gateway、未改 DeepSeek 配置。
- 未修改 AgentRunner / DAG 核心执行路径（仅增量门控）。
- 未修改 `Models.tsx` 既有 TS 错误（范围外）。

## 8. 结论

RC12 实现完整、真实落库、增量且不触碰既有能力。**PASS**

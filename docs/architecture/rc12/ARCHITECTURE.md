# RC12 架构设计（ARCHITECTURE）

RC12 在 RC11.7 冻结的 Runtime 与 Sidecar 之上，构建 **Research Project Management（科研项目管理）** 内核。它不改变 Runtime 适配层，不接管证据验证（RC6）与论文修订（RC8）能力，而是补齐**项目级**的规划、记忆、风险、进度与 DAG 工作流控制面。

## 1. 设计目标

1. 科研项目可创建、编辑、归档，具备完整研究元数据（研究问题、范围、方法、标签、成员、目标）。
2. 项目内建**项目记忆**（goal / open_question / limitation）与**项目风险**记录，支持状态流转。
3. 项目与 DAG 工作流打通：节点支持优先级、指派、审批门控、输出与日志；运行支持暂停/恢复。
4. 项目进度（phases / milestones / DAG / 预算）可聚合查询。
5. 通过对话确认计划即可创建带完整研究元数据的项目。
6. 项目级数据严格隔离，记忆与风险不跨项目泄露。

## 2. 分层架构

```
┌─────────────────────────────────────────────┐
│ 前端  Projects.tsx / ConversationWorkspace    │
│       (web live-client / desktop Tauri)       │
├─────────────────────────────────────────────┤
│ API 层  runtime/sidecar/server.py             │
│   项目/记忆/风险/预算/DAG pause·resume·approve │
├─────────────────────────────────────────────┤
│ 服务层  runtime/thesis/project_manager.py     │
│   CRUD / clone / memory / risk / context /    │
│   progress / research_plan / export·import   │
├─────────────────────────────────────────────┤
│ 工作流  runtime/harness/dag_scheduler.py      │
│   pause/resume / 审批门控 / 优先级 / 节点输出  │
│   orchestrator.py · conversation.py           │
├─────────────────────────────────────────────┤
│ 数据层  runtime/sidecar/store.py (SQLite v24) │
│   projects / project_memories / project_risks │
│   dag_nodes / dag_runs / phases / milestones │
└─────────────────────────────────────────────┘
```

## 3. 模块职责

### 3.1 数据层（store.py）
- 纯增量迁移 v24，新增项目研究字段、`project_memories`、`project_risks` 表及索引，扩展 `dag_nodes` / `dag_runs` 控制列。
- 提供 `PROJECT_MEMORY_KINDS`、`PROJECT_RISK_SEVERITIES`、`PROJECT_RISK_STATUSES` 常量做写入校验。
- 提供项目记忆 / 风险的原子读写方法，全部事务内完成。

### 3.2 服务层（project_manager.py）
- 项目 CRUD + 搜索 + 克隆（复制 phases/milestones/memory/risks/collection，不动源项目）。
- 项目记忆：`add/list/get/update_memory` + `project_context`（按项目分组，不跨项目）。
- 项目风险：`add_risk/list_risks/set_risk_status`。
- 进度聚合：`get_progress`（phases / milestones / DAG runs·nodes / 预算）。
- 研究计划：`get_research_plan`；导入导出：`export_project/import_project`；快照：`create/list/restore_snapshot`。

### 3.3 工作流层（dag_scheduler.py / orchestrator.py / conversation.py）
- DAG 调度循环接入**暂停门控**（读 `dag_runs.paused`）与**审批门控**（`requires_approval` 且未 `approved` 不 dispatch）。
- 节点按 `priority` 排序，记录 `assignee/outputs/log_path`。
- `pause/resume/approve_node` 提供运行级与节点级控制。
- 对话编排：计划确认后创建带研究元数据的项目，记录 goal/open_question/limitation 记忆，生成真实任务。

### 3.4 API 层（server.py）
- 项目：搜索、克隆、上下文、记忆（GET/POST/PUT）、风险（GET/POST/status）、预算、PATCH 扩展字段、POST 创建透传 RC12 字段（兼容 camelCase + snake_case）。
- DAG：`/dag/runs/{id}/pause`、`/resume`、`/nodes/{nid}/approve`、节点 PATCH。

### 3.5 前端层
- `packages/contracts/ts/types.ts`：`ProjectInfo` 扩展 RC12 字段，新增 `ProjectMemory/ProjectRisk/ProjectBudget`，`TaskPlan` 增加研究字段。
- 客户端：`packages/contracts/ts/client.ts`、`apps/web/src/live-client.ts`（HTTP）、`apps/desktop/src/client.ts` + `lib.rs`（Tauri invoke）。
- 页面：`Projects.tsx`（搜索/研究信息/记忆/风险/预算/文件）、`ConversationWorkspace.tsx`（计划卡片展示新字段）。

## 4. 数据流

1. **创建项目**：API `POST /projects` → `create_project`（写入研究字段）→ `projects` 表。
2. **对话建项**：`orchestrator.confirm_plan` → 创建项目 + 写入记忆 → 生成 DAG 任务。
3. **记忆/风险**：前端 → API → service → `project_memories` / `project_risks` 表（项目隔离）。
4. **DAG 控制**：前端 pause/resume → `dag_scheduler` → `dag_runs.paused`；审批 → `dag_nodes.approval_state` → 调度门控。
5. **进度聚合**：`get_progress` 汇总 phases/milestones/DAG/预算 → API → 前端展示。

## 5. 隔离与安全边界

- 项目记忆、风险、集合、日志均以 `project_id` 为作用域，`project_context` 绝不跨项目聚合。
- 归档项目受保护：删除/覆写需审批，归档状态在搜索中默认排除。
- 预算统计来自真实 `llm_call_log` 聚合（`input_tokens/output_tokens/actual_cost`），非估算。

## 6. 不触碰的既有能力

- 不修改 Provider Gateway、不改 DeepSeek API 配置。
- 不重构 Agent Runtime / AgentRunner / DAG 核心执行（仅增量接入门控与控制字段）。
- 不重复建设 RC6 证据验证、RC8 论文修订。

## 7. 结论

RC12 架构为**增量、分层、项目隔离**设计，复用既有 Sidecar/Store/Runtime，未引入破坏性变更。**PASS**

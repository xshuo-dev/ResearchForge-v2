# RC12 前后端联通矩阵（RC12_FRONTEND_BACKEND_MATRIX）

本矩阵核对 RC12 每个能力在**后端服务/API**与**前端契约/客户端/页面**的对应实现，确认前后端联通无缺口。

## 1. 项目（Projects）

| 能力 | 后端服务 | 后端 API | 前端契约/客户端 | 前端页面 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 创建项目（含研究字段） | `create_project` | `POST /projects` | `createProject`（web/desktop） | Projects.tsx | PASS |
| 查询项目 | `get_project` | `GET /projects/{id}` | `getProject` | Projects.tsx | PASS |
| 列表/搜索项目 | `list/search_projects` | `GET /projects?q=&includeArchived=` | `listProjects` | Projects.tsx | PASS |
| 更新项目 | `update_project` | `PATCH /projects/{id}` | `updateProject` | Projects.tsx | PASS |
| 归档项目 | `archive_project` | `POST /projects/{id}/archive` | `archiveProject` | Projects.tsx | PASS |
| 克隆项目 | `clone_project` | `POST /projects/clone` | `cloneProject` | Projects.tsx | PASS |
| 项目预算 | `_budget_stats` | `GET /projects/{id}/budget` | `getProjectBudget` | Projects.tsx | PASS |

## 2. 项目记忆（Project Memory）

| 能力 | 后端服务 | 后端 API | 前端契约/客户端 | 前端页面 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 列表记忆 | `list_memories` | `GET /projects/{id}/memory` | `listProjectMemories` | Projects.tsx | PASS |
| 新增记忆 | `add_memory` | `POST /projects/{id}/memory` | `addProjectMemory` | Projects.tsx | PASS |
| 更新记忆 | `update_memory` | `PUT /projects/{id}/memory/{mid}` | `updateProjectMemory` | Projects.tsx | PASS |
| 项目上下文 | `project_context` | `GET /projects/{id}/context` | `getProjectContext` | Projects.tsx | PASS |

## 3. 项目风险（Project Risks）

| 能力 | 后端服务 | 后端 API | 前端契约/客户端 | 前端页面 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 列表风险 | `list_risks` | `GET /projects/{id}/risks` | `listProjectRisks` | Projects.tsx | PASS |
| 新增风险 | `add_risk` | `POST /projects/{id}/risks` | `addProjectRisk` | Projects.tsx | PASS |
| 更新风险状态 | `set_risk_status` | `POST /projects/{id}/risks/{rid}/status` | `setProjectRiskStatus` | Projects.tsx | PASS |

## 4. DAG 控制面（DAG Control）

| 能力 | 后端服务 | 后端 API | 前端契约/客户端 | 前端页面 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 暂停运行 | `dag.pause` | `POST /dag/runs/{id}/pause` | `pauseDagRun` | ConversationWorkspace.tsx | PASS |
| 恢复运行 | `dag.resume` | `POST /dag/runs/{id}/resume` | `resumeDagRun` | ConversationWorkspace.tsx | PASS |
| 审批节点 | `dag.approve_node` | `POST /dag/runs/{id}/nodes/{nid}/approve` | `approveDagNode` | ConversationWorkspace.tsx | PASS |
| 更新节点 | `dag` 节点 PATCH | `PATCH /dag/runs/{id}/nodes/{nid}` | 节点更新 | ConversationWorkspace.tsx | PASS |

## 5. 对话建项（Conversation）

| 能力 | 后端服务 | 后端 API | 前端契约/客户端 | 前端页面 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 计划展示研究字段 | `orchestrator.confirm_plan` | 对话路由 | `TaskPlan` 新字段 | ConversationWorkspace.tsx | PASS |
| 确认计划建项 | `confirm_plan` | 对话路由 | 确认动作 | ConversationWorkspace.tsx | PASS |

## 6. 契约与客户端实现

| 层 | 文件 | 内容 |
| --- | --- | --- |
| 类型契约 | `packages/contracts/ts/types.ts` | `ProjectInfo` 扩展 + `ProjectMemory/ProjectRisk/ProjectBudget` + `TaskPlan` 字段 |
| 契约客户端 | `packages/contracts/ts/client.ts` | RC12 方法定义 |
| Web 客户端 | `apps/web/src/live-client.ts` | HTTP 实现（新增文件） |
| Desktop 客户端 | `apps/desktop/src/client.ts` | Tauri `invoke` 实现 |
| Tauri 命令 | `apps/desktop/src-tauri/src/lib.rs` | 11 个 RC12 命令 + `generate_handler!` 注册 |
| Python 契约 | `packages/contracts/python/rf_contracts/__init__.py` | 契约同步 |
| 导出 | `packages/contracts/ts/index.ts` | 导出同步 |

## 7. 联通验证

- Web 与 Desktop 双端客户端方法与后端 API 一一对应，无缺失。
- E2E 测试通过真实 HTTP 验证前端调用的后端路径真实可用。
- 前端 tsc 检查 RC12 文件零错误，契约类型与实现一致。

## 8. 结论

RC12 前后端联通完整，每个能力在后端服务、API、前端契约、客户端、页面均有对应实现，无缺口。**PASS**

# RC12 API 契约（API_CONTRACT）

RC12 在既有 Sidecar HTTP 之上新增项目管理、项目记忆/风险、预算、DAG 控制面接口。所有接口返回 JSON，错误以 `{ "error": "..." }` 形式返回。

## 1. 项目（Projects）

### 创建项目 `POST /projects`
- 请求：`name, root`（必填），可选 RC12 研究字段。
- 兼容字段命名：同时接受 `camelCase` 与 `snake_case`（如 `researchQuestions` / `research_questions`）。
- 研究字段：`research_questions, scope, method, tags, members, config, goals`。
- 响应：`{ "project": { ... } }`。

### 查询 / 搜索 `GET /projects`
- 查询参数：`q`（搜索词，匹配 name/scope/method/tags）、`includeArchived`（是否包含归档）。
- 响应：`{ "projects": [ ... ] }`。

### 项目详情 `GET /projects/{id}`
- 响应：`{ "project": { ... } }`。

### 更新项目 `PATCH /projects/{id}`
- 请求：任意 RC12 研究字段子集。
- 列表字段（`research_questions/tags/members/goals`）做合并写入。

### 克隆项目 `POST /projects/clone`
- 请求：`{ "sourceId": "...", "name": "..." }`。
- 行为：复制项目记录 + phases/milestones/记忆/风险/集合，生成新 `project_id` 与 `root`，**不动源项目**。
- 响应：`{ "project": { ... } }`。

### 项目上下文 `GET /projects/{id}/context`
- 响应：`{ "context": { "memories": { goal:[...], open_question:[...], limitation:[...] }, "risks": [...] } }`。
- **仅本项目**记忆与风险，不跨项目聚合。

### 项目预算 `GET /projects/{id}/budget`
- 响应：`{ "budget": { "input_tokens": N, "output_tokens": N, "actual_cost": F } }`。
- 数据来源：真实 `llm_call_log` 聚合，非估算。

## 2. 项目记忆（Project Memory）

### 列表 `GET /projects/{id}/memory`
- 响应：`{ "memories": [ ... ] }`。

### 新增 `POST /projects/{id}/memory`
- 请求：`{ "kind": "goal|open_question|limitation", "title": "...", "body": "..." }`。
- `kind` 必须在 `PROJECT_MEMORY_KINDS` 内，否则 400。

### 更新 `PUT /projects/{id}/memory/{memoryId}`
- 请求：`{ "title": "...", "body": "..." }`。

## 3. 项目风险（Project Risks）

### 列表 `GET /projects/{id}/risks?status=open`
- 可选 `status` 过滤。

### 新增 `POST /projects/{id}/risks`
- 请求：`{ "title": "...", "detail": "...", "severity": "low|medium|high|critical" }`。
- `severity` 非法返回 400。

### 更新状态 `POST /projects/{id}/risks/{riskId}/status`
- 请求：`{ "status": "open|mitigated|accepted|closed" }`。
- `status` 非法返回 400。

## 4. DAG 控制面（DAG Control）

### 暂停运行 `POST /dag/runs/{runId}/pause`
- 设置 `dag_runs.paused = 1`，调度循环停止 dispatch 新节点。
- 响应：`{ "run_id": "...", "paused": true }`。

### 恢复运行 `POST /dag/runs/{runId}/resume`
- 清除暂停标志，恢复调度。

### 审批节点 `POST /dag/runs/{runId}/nodes/{nodeId}/approve`
- 请求：`{ "approved": true|false }`。
- 写入 `dag_nodes.approval_state`；`requires_approval` 节点未 approved 时不 dispatch。

### 更新节点 `PATCH /dag/runs/{runId}/nodes/{nodeId}`
- 请求：节点控制字段子集（`priority/assignee/requires_approval/outputs/log_path`）。

## 5. 错误类型

| 错误 | 触发 | HTTP |
| --- | --- | --- |
| 实体不存在（项目/记忆/风险/节点/运行） | ID 无效 | 404 |
| 字段校验失败（kind/severity/status 非法） | 枚举校验 | 400 |
| 关系不合法（如跨项目写入） | 作用域校验 | 400 |
| Store 层错误（外键/约束） | `StoreError` | 400/500 |

- 参数验证在服务层完成，ID 与关系完整性检查在事务内完成。
- 防止重复关系：记忆/风险主键 `(project_id, id)` 天然去重，节点审批状态幂等。

## 6. 前端契约同步

- `packages/contracts/ts/types.ts`：`ProjectInfo` 扩展 RC12 字段，新增 `ProjectMemory/ProjectRisk/ProjectBudget`，`TaskPlan` 增加 `goals/researchQuestions/scope/method`。
- Web：`apps/web/src/live-client.ts`（HTTP）。
- Desktop：`apps/desktop/src/client.ts` + `apps/desktop/src-tauri/src/lib.rs`（Tauri `invoke`，11 个命令）。

## 7. 结论

API 契约完整、参数校验完备、错误类型明确、前后端契约同步。**PASS**

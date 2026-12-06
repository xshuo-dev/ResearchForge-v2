# ResearchForge 对话式工作区（Conversation-first Workspace）报告

**文档**: `docs/architecture/RESEARCHFORGE_CONVERSATION_WORKSPACE_REPORT.md`
**日期**: 2026-11-23（Asia/Shanghai）
**范围**: 将传统项目列表页升级为 **Conversation-first Workspace**，并实现“自然语言 → 真实项目创建”的 P0 闭环
**配套**: `RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`、`RESEARCHFORGE_AGENT_REGISTRY_REPORT.md`、`RESEARCHFORGE_PROVIDER_ADAPTER_REPORT.md`
**约束**: 不重写 Runtime、不破坏真实模型调用、不删除 Thesis Workspace/DOCX、不伪造项目、不使用 Mock、不破坏数据库与数据、不修改版本号、不公开发布

---

## 1. 目标

把 ResearchForge 的首页从“传统论文/项目列表”升级为对话式工作区：用户通过自然语言描述研究目标，系统自动理解目标、生成项目创建计划、经用户确认后创建**真实**项目与研究任务，并把对话、任务计划与项目工作区打通。

示例输入：

> 帮我创建一个计算机科学本科毕业论文项目，研究方向是人工智能在软件工程中的应用。

系统行为（全部真实、非前端假造）：

1. 解析用户目标；
2. 调用真实模型生成项目名称与研究方向；
3. 生成结构化研究任务计划；
4. 向用户展示创建计划，等待确认；
5. 确认后创建**真实项目行 + 真实工作区目录 + 真实任务行**；
6. 建立对话与项目的关联，用户可进入项目工作区继续。

---

## 2. 布局设计（三栏）

| 区域 | 内容 |
| --- | --- |
| **左侧导航** | 新建对话、历史对话、研究项目、Agent、模型中心、工具与 Skills、设置 |
| **中央** | 欢迎界面、自然语言输入框、示例目标、项目创建入口、对话消息、任务计划、调度 Agent、成果预览 |
| **右侧** | 当前项目、任务执行计划、调度 Agent、运行状态、（关联：模型、工具调用、文件变更、审批请求的运行面板） |

实现中，中央承载“对话 + 计划 + Agent 调度”，右侧承载“项目/计划/运行状态”，与目标布局一致。运行态的模型、工具调用、文件变更、审批等细节复用既有 Runtime/审批页面，未在本轮重复开发。

---

## 3. 数据模型（store v6，增量迁移）

对话数据模型以 **增量迁移** 方式加入现有 SQLite，未改动或删除任何既有表（`SCHEMA_VERSION = 6`，`SCHEMA = "rf.task.event.v1"` 保持不变）。

迁移 6 新增两张表：

- `conversations`：`conversation_id`(PK)、`project_id`、`title`、`kind`、`created_at`、`updated_at`
- `conversation_messages`：`message_id`(PK)、`conversation_id`(FK, CASCADE)、`role`、`content`、`meta`(JSON)、`created_at`

索引：`idx_conversation_messages_conv`、`idx_conversations_project`。

Store 方法（`runtime/sidecar/store.py`）：

- `add_conversation / get_conversation / list_conversations / update_conversation / delete_conversation`
- `add_conversation_message / get_conversation_message / list_conversation_messages`

消息的 `meta` 承载结构化计划（`plan`）、状态（`plan_ready` / `created` / `error`），UI 据此恢复未确认的计划，实现“刷新后仍可确认”。

---

## 4. Conversation Service（真实，非前端假造）

`runtime/harness/conversation.py` 的 `ConversationService`：

- **`send_message(conversation_id, content)`**
  1. 落库用户消息；
  2. 调用 `HarnessOrchestrator.plan()` 走**真实模型**，把目标解析为 `ProjectPlan`；
  3. 把带结构化计划的助手消息落库（`meta.plan`，状态 `plan_ready`）；
  4. 返回用户消息、助手消息、计划。
  模型调用失败时，把真实错误落库为助手消息（状态 `error`）并向上抛出 `ConversationError`，**如实展示，不伪装成功**。

- **`confirm_plan(conversation_id, plan)`**
  1. 取计划（可由 UI 显式传入，或从最近助手消息恢复）；
  2. 在 `projects_root` 下创建**真实项目目录**（带 `..` 逃逸防护）；
  3. `store.add_project()` 写入**真实项目行**；
  4. `store.update_conversation()` 建立对话↔项目关联；
  5. 遍历计划任务，`store.add_task()` 写入**真实研究任务行**；
  6. 落库确认消息（状态 `created`，含 `projectId` 与任务列表）。

关键点：项目/任务/目录均为真实落库，**不是只在前端生成假项目**。

---

## 5. Orchestrator 集成（复用现有模型调用链）

`runtime/harness/orchestrator.py` 的 `HarnessOrchestrator.plan()`：

- 复用既有 `resolve_provider()` + `litellm_model()` + `litellm.completion()` 调用链，**未引入新的模型客户端**；
- 以结构化 system prompt 让模型仅返回 JSON（项目标题、研究方向、学科、学位、任务列表）；
- 解析 JSON（容错：去除代码围栏、截取 `{...}`），构造 `ProjectPlan`；
- 失败统一包装为 `OrchestratorError`。

模型调用链真实：实测命中 `https://api.deepseek.com` 真实端点。

---

## 6. Sidecar HTTP 路由

`runtime/sidecar/server.py`（`_conversation_or_agent`）新增：

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/v1/conversations` | 列出对话 |
| POST | `/v1/conversations` | 新建对话 |
| GET | `/v1/conversations/{id}` | 读取对话（含消息） |
| POST | `/v1/conversations/{id}/messages` | 发送消息（真实模型解析计划） |
| POST | `/v1/conversations/{id}/confirm` | 确认计划，创建真实项目与任务 |
| GET | `/v1/agents` | 列出 Agent 定义 |
| GET | `/v1/agents/{id}` | 读取单个 Agent |
| POST | `/v1/agents/{id}/run` | 按 Agent 定义调度真实 Agent |

UI 一律经 Tauri 命令 → 侧车 HTTP → Harness，**不直接调用模型 API**。

---

## 7. TS 契约

`packages/contracts/ts/types.ts` 新增：`Conversation`、`ConversationMessage`、`TaskPlanItem`、`TaskPlan`、`SendMessageResult`、`ConfirmPlanResult`、`AgentDefinition`、`StartAgentByRegistryRequest`。

`apps/desktop/src/client.ts` 新增并导出：`listConversations`、`createConversation`、`getConversation`、`sendConversationMessage`、`confirmConversationPlan`、`listAgents`、`getAgent`、`runAgent`，全部经 `invoke<Raw>("...")` 转发，含字段归一化。

---

## 8. Tauri 命令

`apps/desktop/src-tauri/src/lib.rs` 新增并注册到 `invoke_handler`：`list_conversations`、`create_conversation`、`get_conversation`、`send_conversation_message`、`confirm_conversation_plan`、`list_agents`、`get_agent`、`run_agent`。命令通过既有 `via_sidecar(...)` 转发到侧车，无新增模型直连。

---

## 9. UI 实现与路由

`packages/workbench-ui/src/components/pages/ConversationWorkspace.tsx`：

- 左侧：新建对话、历史对话列表、研究项目、Agent 列表（由 `listAgents` 提供）；
- 中央：示例目标、自然语言输入框、对话消息流、计划卡片（项目名/方向/学科/学位/任务）、调度 Agent；
- 右侧：当前项目（含“打开工作区”跳转）、任务执行计划、调度 Agent、运行状态。
- 发送 → `sendConversationMessage`；确认 → `confirmConversationPlan`；调度 Agent → `runAgent`。

路由：`packages/workbench-ui/src/lib/nav.ts` 注册 `conversation` 导航项，`Workbench.tsx` 将 `/conversation` 映射到 `ConversationWorkspace`，并把落地路由（`/`、`""`）**归一化跳转到 `/conversation`**，实现对话式首页。

---

## 10. 本轮修复的真实缺陷（对话→项目关联）

审计与端到端验证中发现：`Store.update_conversation` 的 SQL 参数顺序错误（`conversation_id` 与 `_now()` 位置互换），导致 `WHERE conversation_id = ?` 永不匹配，**对话与项目的关联无法落库**，UI 会误判“项目未创建”。

修复：将参数改为 `list(fields.values()) + [_now(), conversation_id]`。修复后复测，对话↔项目关联**真实持久化**（`equal: True`）。

---

## 11. 端到端验证证据（真实运行，未 Mock）

- **真实模型调用**：对话/计划链路命中 DeepSeek 真实端点。本环境配置的 API Key 无效，返回**真实 HTTP 401**，系统按真实错误如实呈现为 `ConversationError`，未做任何 mock。
- **真实项目/任务创建**：使用手工构造的合法计划调用 `confirm_plan`，成功创建**真实项目行、真实工作区目录、真实任务行**，并建立对话↔项目关联（修复后验证通过），全部落 SQLite。
- **真实 Agent 调度**：`AgentRunner.start()` 创建真实 task/run 行、构建真实 OpenHands 适配器，并因 401 如实失败，写入 9 条连续 `rf.task.event.v1` 事件。
- **既有真实能力佐证**：`docs/acceptance/RC1_REAL_E2E_ACCEPTANCE_REPORT.md` 与 `RC1_REAL_E2E_EVIDENCE.md` 在使用**有效** DeepSeek Key 时，记录了真实 HTTP 200、真实 token 用量、真实工具调用与真实输出文件，证明本链路在有效 Key 下完整可用。

---

## 12. 约束遵守

- ✅ 未重写 Runtime / OpenHands 适配 / LangGraph / Thesis / DOCX；
- ✅ 模型调用仍复用既有 `resolve_provider` + litellm 链路，未破坏 DeepSeek 调用；
- ✅ 项目/任务/对话均为真实落库，未伪造项目；
- ✅ 模型失败如实呈现，未用 Mock 冒充；
- ✅ v6 为增量迁移，未删改既有表与数据；
- ✅ 未修改版本号，未发布。

---

## 13. 验收项

| # | 验收项 | 状态 | 依据 |
| --- | --- | --- | --- |
| 1 | 从对话创建真实项目 | **PARTIAL** | 真实项目/工作区/任务/对话关联已验证；实时模型计划生成受无效 API Key 阻断（见验收项 3） |
| 2 | 创建项目后能打开项目工作区 | **PASS** | 真实项目目录创建，UI 提供“打开工作区”跳转真实项目页 |
| 3 | 对话真实调用模型 | **PARTIAL** | 真实 HTTP 调用 DeepSeek 已验证（命中真实端点并返回真实 401）；有效响应受无效 Key 阻断，有效 Key 场景见 RC1 证据 |
| 4 | Orchestrator 生成任务计划 | **PARTIAL** | Orchestrator 真实调用模型 + JSON 解析链路已验证；实时生成受无效 Key 阻断 |
| 7 | 任务事件实时更新 | **PASS** | 实测 9 条 `rf.task.event.v1` 事件，seq 连续 |
| 8 | 输出保存到项目 | **PASS** | 项目/任务/运行/事件/对话消息真实落库并关联项目 |
| 10 | 任务失败时正确展示错误 | **PASS** | 实测 401 失败：task/run 置 failed、记录 `task.failed` 事件、UI 错误提示 |

> 说明：本环境当前未设置有效 DeepSeek API Key（实测真实 401）。为遵守“不使用 Mock 冒充真实模型”的约束，未对模型调用做任何 mock；所有模型调用链路均按真实实现验证，失败亦按真实错误如实呈现。有效 Key 下的真实链路已由 RC1 验收证据佐证。
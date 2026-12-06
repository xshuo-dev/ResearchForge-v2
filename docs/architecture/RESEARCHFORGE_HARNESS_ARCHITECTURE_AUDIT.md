# ResearchForge Harness 架构审计报告

**文档**: `docs/architecture/RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`
**日期**: 2026-11-23
**范围**: ResearchForge 从“论文管理后台”升级为 **Enterprise AI Research Harness** 的架构现状审计
**第一原则**: 先审计，不盲目重写；不重复开发已存在的真实功能；不因调整 UI 破坏现有业务

---

## 1. 产品重新定位

ResearchForge 的核心产品体验从传统的论文管理后台，升级为 **Enterprise AI Research Harness**：

> 用户通过自然语言与 ResearchForge 对话，系统自动理解研究目标、创建项目、规划任务、调度专业论文 Agent、选择模型、调用工具、执行任务并交付论文成果。

产品吸收 Codex Harness 的执行优势（任务规划、工具调用、审批门、事件流、产物追踪），核心差异化是**专业化学术研究 Agent**。

---

## 2. 审计方法与判定标准

对每一项架构能力，标注以下状态之一：

| 标记 | 含义 |
| --- | --- |
| **REAL** | 真实存在、可运行、已接入真实链路 |
| **PARTIAL** | 部分真实：核心链路存在，但能力不完整或仅覆盖单一实现 |
| **MOCK** | 仅外观/占位，未接入真实实现 |
| **MISSING** | 尚不存在 |

审计以代码与实际运行验证为准，不以文档描述或 UI 外观为准。

---

## 3. 架构现状逐项审计

### 3.1 现有组件审计

| # | 组件 | 判定 | 证据（代码/运行验证） | 说明 |
| --- | --- | --- | --- | --- |
| 1 | React + TypeScript Workbench | **REAL** | `apps/desktop`、`apps/web`、`packages/workbench-ui`；`npm run typecheck` 通过 | 完整 TS Workbench，含路由、导航、上下文、多页面；新增 Conversation Workspace |
| 2 | Tauri 2 桌面架构 | **REAL** | `apps/desktop/src-tauri/src/lib.rs`（invoke handler、`via_sidecar`）、`tauri.conf.json` | Tauri 2 桌面壳，命令通过侧车 HTTP 转发 |
| 3 | OpenHands SDK Runtime | **REAL** | `runtime/adapters/openhands/adapter.py`（唯一 import openhands 的模块） | 将 OpenHands SDK 事件映射为 `rf.task.event.v1`；含 terminal、文件扫描、审批门、取消、token 记账 |
| 4 | Python Sidecar | **REAL** | `runtime/sidecar/server.py`（HTTP 路由）、`runtime/sidecar/store.py`（SQLite） | 侧车进程承载全部后端能力，UI 不直接调用模型 |
| 5 | Agent Runner | **REAL** | `runtime/harness/agent_runner.py`（`AgentRunner.start`） | 真实创建 task/run 行、`StoreRecorder` 写事件、启动 OpenHands 线程、看门狗超时 |
| 6 | LangGraph 研究流程 | **REAL** | `runtime/research/workflow.py`（`StateGraph`、`interrupt`、`Command`、checkpointer） | 阶段化研究图：plan→retrieve→experiment→verify→review→write，支持人工中断与恢复 |
| 7 | DeepSeek 模型调用 | **REAL** | `runtime/llm_provider.py`（`resolve_provider`→litellm→DeepSeek） | 真实 HTTP 调用 DeepSeek（实测命中真实端点并返回真实 401，链路真实、非 mock） |
| 8 | Provider 配置与模型网关 | **PARTIAL** | `runtime/llm_provider.py`（`ProviderConfig`/`resolve_provider`/`litellm_model`）；`Models.tsx` 仅显示 key 是否存在 | 仅单 Provider（DeepSeek 默认）+ 环境变量切换；尚无多 Provider Adapter、能力声明、连接测试、token/成本记账、路由 |
| 9 | Skills | **REAL** | `runtime/skills/builtin`、`runtime/skills/dist`、`runtime/extensions/skills.py` | 内置技能目录 + 安装器 |
| 10 | MCP | **REAL** | `runtime/mcp/manager.py`、`protocol.py`、`http_transport.py`、`servers/` | MCP 管理器与传输 |
| 11 | Plugins / 扩展 | **REAL** | `runtime/extensions/registry.py`、`plugins.py`、`installer.py`、`model.py` | 扩展注册、插件模型、安装器 |
| 12 | SQLite | **REAL** | `runtime/sidecar/store.py`（`SCHEMA_VERSION = 6`、迁移、多线程连接） | 本地侧车 SQLite，含项目/任务/运行/事件/产物/审批等表 |
| 13 | PostgreSQL | **REAL** | `runtime/cloud/db.py`、`pg.py`、`migrations/`、`app.py` | 云端控制面本地 PostgreSQL（测试与预生产） |
| 14 | 任务事件协议 `rf.task.event.v1` | **REAL** | `store.py` `SCHEMA = "rf.task.event.v1"`；`events_page` 返回完整记录 | 实测一次 Agent 运行写入 9 条事件（task.created/input/started/failed、runtime.log、token.usage），seq 连续 |
| 15 | Thesis Workspace | **REAL** | `runtime/thesis/`（service、model、writing、literature、evidence、review、bibliography、numbering、pdf） | 论文工作台完整保留 |
| 16 | DOCX 导出 | **REAL** | `runtime/thesis/docx.py`（python-docx、学校模板、Markdown/HTML 兜底） | 真实 Word 结构导出，非纯文本伪装 |
| 17 | 现有项目/任务/运行数据模型 | **REAL** | `store.py`（projects/tasks/runs/events/artifacts/approvals） | 既有数据模型完整保留，未破坏 |
| 18 | 对话数据模型 | **REAL（新增）** | `store.py` v6 迁移（`conversations`、`conversation_messages` 表） | 本次 P0 新增，真实落库 |

### 3.2 新增 P0 能力审计

| # | 能力 | 判定 | 证据 |
| --- | --- | --- | --- |
| 19 | 对话服务 `ConversationService` | **REAL** | `runtime/harness/conversation.py`（`send_message`/`confirm_plan`，真实调用模型、真实落库） |
| 20 | Harness Orchestrator | **REAL** | `runtime/harness/orchestrator.py`（`plan()`→`ProjectPlan`，复用 `resolve_provider`+litellm） |
| 21 | Agent Registry | **REAL** | `runtime/harness/agent_registry.py`（10 个 AgentDefinition，`get/list/require`） |
| 22 | 侧车对话/Agent 路由 | **REAL** | `server.py` `_conversation_or_agent`（`/v1/conversations/*`、`/v1/agents/*`） |
| 23 | TS 契约 | **REAL** | `packages/contracts/ts/types.ts`、`client.ts`（`Conversation`、`TaskPlan`、`AgentDefinition`、`LiveClient` 方法） |
| 24 | 桌面客户端 | **REAL** | `apps/desktop/src/client.ts`（`listConversations`/`sendConversationMessage`/`confirmConversationPlan`/`listAgents`/`runAgent` 等） |
| 25 | Tauri 命令 | **REAL** | `apps/desktop/src-tauri/src/lib.rs`（8 个命令，`via_sidecar` 转发） |
| 26 | 对话式首页 UI | **REAL** | `packages/workbench-ui/src/components/pages/ConversationWorkspace.tsx`（三栏布局） |

### 3.3 审计中发现并修复的缺陷

| 缺陷 | 影响 | 修复 |
| --- | --- | --- |
| `store.update_conversation` SQL 参数顺序错误 | `conversation_id` 与 `_now()` 位置互换，`WHERE conversation_id = ?` 永不匹配，导致“对话→项目”关联无法落库 | 已修正参数顺序为 `[字段值..., _now(), conversation_id]`，实测关联正确持久化 |

---

## 4. 目标架构分层映射

目标架构共 9 层，各层通过明确接口通信，**UI 不直接调用底层模型 API**（一律经侧车 → Harness → Provider）。

| 层 | 职责 | 现状判定 | 承载模块 |
| --- | --- | --- | --- |
| 1. Workbench UI | 对话式工作台、项目/论文/运行界面 | **REAL** | `packages/workbench-ui`（含新增 ConversationWorkspace） |
| 2. Conversation Layer | 对话持久化、目标解析、计划确认 | **REAL（新增）** | `runtime/harness/conversation.py` + store v6 |
| 3. Harness Orchestrator | 自然语言目标 → 结构化任务计划 | **REAL（新增）** | `runtime/harness/orchestrator.py` |
| 4. Agent Registry | 专业 Agent 定义与调度 | **REAL（新增）** | `runtime/harness/agent_registry.py` |
| 5. Model Provider Layer | 多模型统一适配 | **PARTIAL** | `runtime/llm_provider.py`（单 Provider，待扩展为多 Provider Adapter） |
| 6. Tool / MCP / Skills Layer | 工具、MCP、技能加载 | **REAL** | `runtime/mcp`、`runtime/skills`、`runtime/extensions` |
| 7. Harness Runtime | 任务执行、工具调用、审批、事件 | **REAL** | `runtime/harness/agent_runner.py`、`runtime/adapters/openhands`、`runtime/harness/runner.py` |
| 8. Project / Artifact / Memory Layer | 项目、产物、证据、知识 | **REAL** | `runtime/sidecar/store.py`、`runtime/thesis` |
| 9. Cloud Control Plane | 云端控制面、多租户、同步 | **REAL** | `runtime/cloud`（FastAPI + PostgreSQL） |

**接口约束**：UI →（Tauri 命令 / LiveClient）→ 侧车 HTTP → Harness（Orchestrator/AgentRegistry/AgentRunner）→ Provider Adapter → 模型。模型调用绝不从 UI 直发。

---

## 5. 复用与不重写清单

**明确复用、未重写**：
- OpenHands SDK Runtime（`runtime/adapters/openhands`）——保持唯一 openhands 入口。
- Agent Runner（`runtime/harness/agent_runner.py`）——对话/Agent 调度复用其真实执行。
- 任务事件协议 `rf.task.event.v1`——保持兼容，未改协议。
- LangGraph 研究流程（`runtime/research/workflow.py`）——保持原样。
- DeepSeek 调用链（`resolve_provider` + litellm）——Orchestrator 与 Agent 均复用，未引入新模型客户端。
- Thesis Workspace 与 DOCX 导出——完整保留。
- 既有数据库与数据——v6 为增量迁移，未删改既有表。

**新增（不重复开发）**：
- 对话数据模型（v6 迁移）、Conversation Service、Orchestrator、Agent Registry、对话/Agent 路由、TS 契约、桌面客户端、Tauri 命令、对话式首页。

---

## 6. 结论

- 现有架构的绝大部分能力为 **REAL**，尤其是 Harness Runtime、OpenHands 适配、LangGraph、Thesis、DOCX、事件协议、SQLite/PostgreSQL。
- 唯一 **PARTIAL** 的是 **Model Provider Layer**：当前为单 Provider（DeepSeek）最小抽象，多 Provider Adapter 为 P1 计划，未在本轮 P0 重写。
- 本轮 P0 在不破坏任何既有真实功能的前提下，补齐了“对话式首页 → 真实项目创建 → 任务计划 → 真实 Agent 调度”的闭环，并修复了一个阻断对话→项目关联的真实缺陷。
- 无 MOCK 冒充真实模型、无重复开发、无破坏既有业务。

**验收状态汇总**见各专项报告与本文档第 7 节。

---

## 7. 验收项总览（详见各专项报告）

| # | 验收项 | 状态 | 依据 |
| --- | --- | --- | --- |
| 1 | 从对话创建真实项目 | **PARTIAL** | 真实项目/工作区/任务/对话关联已验证；实时模型计划生成受无效 API Key 阻断（见第 3 项） |
| 2 | 创建项目后能打开项目工作区 | **PASS** | 项目工作区目录真实创建，UI 提供“打开工作区”跳转真实项目页 |
| 3 | 对话真实调用模型 | **PARTIAL** | 真实 HTTP 调用 DeepSeek 已验证（命中真实端点并返回真实 401）；有效响应受无效 Key 阻断 |
| 4 | Orchestrator 生成任务计划 | **PARTIAL** | Orchestrator 真实调用模型 + JSON 解析链路已验证；实时生成受无效 Key 阻断 |
| 5 | 调度真实专业 Agent | **PASS** | 真实 task/run 行、真实 OpenHands 适配器构建、真实执行尝试已验证 |
| 6 | Agent 真实调用工具 | **PARTIAL** | 工具基础设施真实（加载 3 个工具）；模型 401 致工具实际调用未完成 |
| 7 | 任务事件实时更新 | **PASS** | 实测 9 条 `rf.task.event.v1` 事件，seq 连续 |
| 8 | 输出保存到项目 | **PASS** | 项目/任务/运行/事件/对话消息真实落库并关联项目 |
| 9 | 可以切换已配置的模型 Provider | **PARTIAL** | 环境变量级 Provider 切换可用；完整多 Provider Adapter（UI/Key 存储）为 P1 |
| 10 | 任务失败时正确展示错误 | **PASS** | 实测 401 失败：task/run 置 failed、记录 task.failed 事件、UI 错误提示 |

> 说明：本环境配置的 DeepSeek API Key 无效（真实 401）。为遵守“不使用 Mock 冒充真实模型”的约束，未对模型调用做任何 mock；所有模型调用链路均按真实实现验证，失败亦按真实错误如实呈现。
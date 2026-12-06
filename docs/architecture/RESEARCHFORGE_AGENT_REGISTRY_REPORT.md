# ResearchForge 专业论文 Agent 注册表（Agent Registry）报告

**文档**: `docs/architecture/RESEARCHFORGE_AGENT_REGISTRY_REPORT.md`
**日期**: 2026-11-23（Asia/Shanghai）
**范围**: Agent Registry 设计与首批 10 个专业论文 Agent 定义，以及与 Harness 执行（AgentRunner / OpenHands）的真实调度集成
**配套**: `RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`、`RESEARCHFORGE_CONVERSATION_WORKSPACE_REPORT.md`、`RESEARCHFORGE_PROVIDER_ADAPTER_REPORT.md`
**约束**: 专业 Agent 不是静态展示卡片；不伪造 Agent 执行；不破坏 Runtime 与 `rf.task.event.v1`

---

## 1. 目标

建立 **Agent Registry** 与独立 Agent 定义，作为“专业化学术研究 Agent”这一核心差异化能力的载体。Agent 定义是**可执行**的真实定义，直接映射到 OpenHands agent turn，而不是只有名称的静态卡片。

支持能力：

- Agent 单独调用；
- Orchestrator 自动调度；
- Agent 之间交接任务（通过计划中的 `agent` 与 `dependsOn` 表达）；
- 任务状态追踪；
- 用户审批；
- 结果回传。

---

## 2. Agent 定义模型

`runtime/harness/agent_registry.py` 的 `AgentDefinition`（dataclass）包含全部要求的字段：

| 字段 | 说明 |
| --- | --- |
| `id` | 稳定标识，用于调度与引用 |
| `name` | 展示名 |
| `role` | 角色一句话描述 |
| `system_instructions` | 注入到 OpenHands agent turn 的系统指令（真实提示词） |
| `supported_tasks` | 该 Agent 支持的任务类型 |
| `allowed_tools` | 允许使用的工具白名单 |
| `model_preference` | 模型偏好（默认 `deepseek-flash`） |
| `input_schema` | 输入 JSON Schema |
| `output_schema` | 输出 JSON Schema |
| `execution_policy` | `single_turn`（单轮）或 `tool_loop`（工具循环） |
| `timeout_seconds` | 超时 |
| `retry_policy` | `maxAttempts` + `backoffSeconds` |

`AgentRegistry` 提供 `register / get / require / list / describe`，`get_registry()` 返回默认注册表。

---

## 3. 首批 10 个专业 Agent

| # | id | 名称 | 角色 | 支持任务 | 工具 | 执行策略 | 超时 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `research-planner` | Research Planner | 将自然语言目标转为可执行研究计划 | parse_goal / create_plan / scope_research | file_read, file_write, terminal | single_turn | — |
| 2 | `literature-agent` | Literature Agent | 检索并整理学术文献 | search_literature / summarize_literature / organize_sources | file_read, file_write, terminal, mcp_search | tool_loop | — |
| 3 | `research-gap-agent` | Research Gap Agent | 从文献综述识别并排序真实研究空白 | identify_gaps / prioritize_gaps | file_read, file_write | single_turn | — |
| 4 | `methodology-agent` | Methodology Agent | 设计可行研究方法 | design_methodology / define_research_questions | file_read, file_write | single_turn | — |
| 5 | `outline-agent` | Outline Agent | 生成论文大纲 | generate_outline / structure_paper | file_read, file_write | single_turn | — |
| 6 | `writing-agent` | Writing Agent | 撰写论文章节 | draft_chapter / rewrite / expand / polish | file_read, file_write, mcp_literature | single_turn | — |
| 7 | `citation-agent` | Citation Agent | 校验引用并生成报告 | verify_citations / format_references | file_read, file_write | single_turn | — |
| 8 | `reviewer-agent` | Reviewer Agent | 审阅章节质量与证据支撑 | review_chapter / review_paper / assess_quality | file_read, file_write | single_turn | — |
| 9 | `data-agent` | Data Agent | 规划研究所需数据 | plan_data / prepare_dataset / validate_data | file_read, file_write, terminal | tool_loop | — |
| 10 | `formatting-agent` | Formatting Agent | 生成模板/格式检查清单 | format_paper / apply_template / check_formatting | file_read, file_write | single_turn | — |

每个 Agent 均带完整的 `system_instructions`、`input_schema`、`output_schema`、`retry_policy`，非空占位。

---

## 4. 执行策略

- **`single_turn`**：直接以 system instructions + 任务请求组成 prompt 执行一轮，适合规划、大纲、写作、引用、审阅、格式化等。
- **`tool_loop`**：允许 Agent 在工具白名单内多轮调用工具（检索、终端、文件），适合文献、数据等需要工具支撑的任务。

Agent 的 `system_instructions` 直接成为 OpenHands agent turn 的系统提示；`allowed_tools` 限定该 Agent 可调用的工具；`model_preference` 用于选择模型。

---

## 5. 调度集成（复用 AgentRunner，不重写 Runtime）

`runtime/sidecar/server.py` 路由 `POST /v1/agents/{id}/run`：

1. 从 `AgentRegistry` 取 Agent 定义（不存在则 404）；
2. 用 `agent.system_instructions + 任务请求` 组合成真实提示词；
3. 调用既有 `AgentRunner.start(...)`，传入 `timeout_seconds=agent.timeout_seconds`；
4. 返回启动结果，并附带该 Agent 的完整定义（`started["agent"] = agent.describe()`）。

`AgentRunner`（`runtime/harness/agent_runner.py`，既有、未重写）负责：创建真实 task/run 行、`StoreRecorder` 写事件、启动 OpenHands 线程、看门狗超时、`approve/deny/cancel` 审批与取消。事件沿用 `rf.task.event.v1`，未改协议。

**任务可追踪字段**：任务目标、执行计划、Agent、模型、工具、输入、输出、审批、日志、最终产物，全部通过既有 task/run/event/artifact 表记录。

---

## 6. 与对话层的协作

- Orchestrator 生成计划时，每个任务标注 `agent` 与 `dependsOn`，实现“计划 → Agent 分配 + 任务依赖”；
- 对话确认计划后，项目内创建真实任务，`agent` 字段保留，作为后续调度依据；
- UI“调度 Agent”入口可对当前项目直接选择 Agent 并提交任务请求（`runAgent`）；
- Agent 执行结果回传：事件流实时更新，输出落项目工作区，审批经既有审批门处理。

---

## 7. 真实调度验证证据（未 Mock）

- 10 个 Agent 定义经 `get_registry().list()` 实际加载，字段完整。
- 通过 `POST /v1/agents/{id}/run`（经 `AgentRunner.start()`）真实调度：
  - 创建**真实 task/run 行**；
  - 构建**真实 OpenHands 适配器**（加载 3 个工具）；
  - 执行**真实 agent turn**（本环境 Key 无效，模型调用返回真实 401，如实失败）；
  - 写入 **9 条连续 `rf.task.event.v1` 事件**：`task.created` / `task.input` / `task.started` / `task.failed`、`runtime.log`、`token.usage`，seq 连续；
  - task / run 状态正确置为 `failed`，错误如实记录。
- 既有真实执行佐证：`docs/acceptance/RC1_REAL_E2E_ACCEPTANCE_REPORT.md` 在使用有效 Key 时记录了真实工具调用（`terminal` / `file_editor` / `task_tracker`）、真实输出文件与真实事件，证明 Agent 在有效 Key 下可真实执行并产出成果。

---

## 8. 约束遵守

- ✅ Agent 为**可执行真实定义**，非静态卡片；
- ✅ 调度复用既有 `AgentRunner` 与 OpenHands 适配，未重写 Runtime；
- ✅ 事件协议保持 `rf.task.event.v1`；
- ✅ 未伪造 Agent 执行；模型失败如实呈现；
- ✅ 未破坏数据库与数据、未修改版本号、未发布。

---

## 9. 验收项

| # | 验收项 | 状态 | 依据 |
| --- | --- | --- | --- |
| 5 | 调度真实专业 Agent | **PASS** | 真实 task/run 行、真实 OpenHands 适配器构建、真实执行尝试已验证；10 个 Agent 定义完整可加载 |
| 6 | Agent 真实调用工具 | **PARTIAL** | 工具基础设施真实（加载 3 个工具）；本环境模型 401 致工具实际调用未完成；有效 Key 下真实工具调用见 RC1 证据 |
| 7 | 任务事件实时更新 | **PASS** | 实测 9 条 `rf.task.event.v1` 事件，seq 连续 |
| 8 | 输出保存到项目 | **PASS** | 项目/任务/运行/事件/产物真实落库并关联项目 |
| 10 | 任务失败时正确展示错误 | **PASS** | 实测 401 失败：task/run 置 failed、记录 `task.failed` 事件、UI 错误提示 |

> 说明：本环境当前未设置有效 DeepSeek API Key（实测真实 401）。为遵守“不使用 Mock 冒充真实模型”的约束，未对模型调用做任何 mock；Agent 调度链路按真实实现验证，失败亦按真实错误如实呈现。有效 Key 下的真实工具调用与执行已由 RC1 验收证据佐证。
# ResearchForge 技术设计说明（交付文档 2/4）

> **文档定位**：本项目对外提交的技术设计说明，描述系统架构、技术栈、Harness 执行机制、Agent 设计、Provider 网关、数据库设计与学术证据系统。
> **审计基线**：Git 分支 `fix/thesis-workspace-delivery-rc1`，HEAD `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 检查点）。
> **审计日期**：2026-11-26（Asia/Shanghai）。
> **编制原则**：全部结论来自**实际代码、实际配置与实际测试**。**规划中的模块不写成已实现功能**；无法核实的内容标记 **NOT VERIFIED**。本文档不输出任何 API Key、密钥前缀或敏感凭据。

---

## 1. 系统总体架构

### 1.1 架构总览

ResearchForge 采用**本地优先、多进程、分层解耦**的架构：桌面壳与 Web 端是纯前端，全部后端能力由**本地 Sidecar 进程**承载，AI 执行经 **Harness Runtime** 驱动，数据统一持久化于 **SQLite**。

```mermaid
flowchart TB
    subgraph Client["客户端层"]
        UI["Workbench UI<br/>packages/workbench-ui<br/>(React + TypeScript)"]
        DESK["Desktop Shell<br/>apps/desktop (Tauri 2)"]
        WEB["Web 静态构建<br/>apps/web"]
    end

    subgraph Sidecar["本地 Sidecar 后端 (runtime/sidecar)"]
        ROUTE["HTTP 路由层<br/>server.py"]
        PROV["Provider Gateway<br/>/v1/provider"]
        CONV["Conversation Workspace<br/>/v1/conversations"]
        AGENT["Agent Registry<br/>/v1/agents"]
        THESIS["Thesis Service<br/>/v1/thesis"]
        RESEARCH["Research 路由<br/>research_routes.py"]
        STREAM["SSE 事件流<br/>/v1/stream"]
    end

    subgraph Runtime["Harness / 执行内核 (runtime/harness)"]
        ORCH["Harness Orchestrator<br/>orchestrator.py"]
        REG["Agent Registry<br/>agent_registry.py"]
        DAG["DAG Scheduler<br/>dag_scheduler.py"]
        RUNNER["AgentRunner<br/>agent_runner.py"]
        EXEC["Local Executor<br/>executor.py"]
        POLICY["Policy / Workspace Policy<br/>policy.py / workspace_policy.py"]
    end

    subgraph AgentRuntime["Agent 运行时 (runtime/adapters)"]
        OH["OpenHands SDK Adapter<br/>adapter.py"]
        EV["事件映射 rf.task.event.v1<br/>events.py"]
    end

    subgraph Model["模型接入"]
        LLM["LLM Provider<br/>llm_provider.py<br/>DeepSeek 官方 API"]
    end

    subgraph Persist["持久化"]
        SQL["SQLite Store<br/>store.py (Schema v13)"]
        EVG["Evidence Graph<br/>evidence_graph.py"]
    end

    subgraph EvSys["学术证据系统 (runtime/thesis)"]
        LITV["Literature Verification<br/>literature_verify.py"]
        PDFE["PDF Evidence Extraction<br/>pdf_extractor.py"]
        SRC["文献源 Crossref / OpenAlex<br/>literature.py"]
    end

    UI --> DESK
    UI --> WEB
    DESK -- "HTTP (launch token)" --> ROUTE
    WEB -- "HTTP" --> ROUTE
    ROUTE --> PROV
    ROUTE --> CONV
    ROUTE --> AGENT
    ROUTE --> THESIS
    ROUTE --> RESEARCH
    ROUTE --> STREAM

    CONV --> ORCH
    AGENT --> RUNNER
    ORCH --> REG
    RESEARCH --> DAG
    DAG --> REG
    DAG --> RUNNER
    RUNNER --> OH
    OH --> EV
    EV --> STREAM
    OH --> EXEC
    EXEC --> POLICY
    RUNNER --> SQL
    ORCH --> LLM
    OH --> LLM
    PROV --> LLM
    ROUTE --> SQL
    THESIS --> EVG
    LITV --> SRC
    LITV --> EVG
    PDFE --> EVG
    EVG --> SQL
    SQL --> STREAM
```

### 1.2 各层职责

| 层 | 组件 | 代码位置 | 职责 |
|---|---|---|---|
| 客户端层 | Workbench UI | `packages/workbench-ui/` | 工作台界面、路由、导航、会话、模型中心、文献、证据、论文等页面 |
| 客户端层 | Desktop Shell | `apps/desktop/`（Tauri 2） | 桌面壳，通过 Tauri 命令经 Sidecar 转发，承载 Webview 展示 UI |
| 客户端层 | Web 构建 | `apps/web/` | Workbench UI 的静态回放构建（回放/展示用途） |
| 后端层 | Sidecar HTTP 路由 | `runtime/sidecar/server.py` | 承载 `/v1/*` 全部路由、鉴权、SSE 流、启动令牌校验 |
| 后端层 | Provider Gateway | `server.py::_provider`、`runtime/llm_provider.py` | 模型 Provider 配置、密钥安全存储、连接测试、统一模型调用 |
| 后端层 | Conversation Workspace | `runtime/harness/conversation.py`、`server.py` | 会话管理、目标解析、计划确认、项目/任务创建 |
| 后端层 | Agent Registry 路由 | `server.py::_conversation_or_agent` | 查询 Agent、触发单 Agent 运行 |
| 后端层 | Thesis Service | `runtime/thesis/service.py`、`server.py::_thesis` | 论文项目/章节/文献/引用/DOCX 导出等能力 |
| 后端层 | Research 路由 | `runtime/sidecar/research_routes.py` | 研究流程运行、外部受控命令、取消/恢复 |
| 执行层 | Harness Orchestrator | `runtime/harness/orchestrator.py` | 把自然语言目标解析为结构化项目计划 |
| 执行层 | Agent Registry | `runtime/harness/agent_registry.py` | 专业科研 Agent 的注册表定义 |
| 执行层 | DAG Scheduler | `runtime/harness/dag_scheduler.py` | 校验、持久化、调度、并行执行 DAG 节点、失败传播、产物验证 |
| 执行层 | AgentRunner | `runtime/harness/agent_runner.py` | 创建 task/run、事件落库、启动 Agent 线程、看门狗超时、取消 |
| 执行层 | Local Executor | `runtime/harness/executor.py` | 本地进程执行、进程树终止、超时/取消、输出截断 |
| 执行层 | Policy | `runtime/harness/policy.py`、`workspace_policy.py` | 命令白名单、路径越界防护、Agent 工作区隔离与写入校验 |
| Agent 运行时 | OpenHands Adapter | `runtime/adapters/openhands/adapter.py` | 唯一导入 `openhands` 的模块，驱动 Agent 循环、工具、审批门、取消 |
| Agent 运行时 | 事件映射 | `runtime/adapters/openhands/events.py` | SDK 事件 → `rf.task.event.v1` 统一契约 |
| 模型层 | LLM Provider | `runtime/llm_provider.py` | Provider 解析、密钥来源、模型名映射 |
| 持久化 | SQLite Store | `runtime/sidecar/store.py` | 全部业务数据、迁移机制、事件日志、备份 |
| 证据 | Evidence Graph | `runtime/thesis/evidence_graph.py` | 证据图数据模型、边、服务层、验证规则、旧数据回填 |
| 证据 | Literature Verification | `runtime/thesis/literature_verify.py` | 六状态文献真实性核验与证据图集成 |
| 证据 | PDF Evidence Extraction | `runtime/thesis/pdf_extractor.py` | PDF 解析、原文证据提取、定位、证据图持久化 |

---

## 2. 技术栈

以下版本号**均来自实际配置文件或运行环境**，非推测。

### 2.1 前端

| 项 | 版本/说明 | 来源 |
|---|---|---|
| 前端框架 | **React 18.3.1** | `package.json`、`apps/desktop/package.json`、`apps/web/package.json` |
| 开发语言 | **TypeScript 5.6.3** | `package.json` devDependencies |
| 构建/打包工具 | **Rollup 4.67.5**（含 `@rollup/plugin-*`） | `package.json` devDependencies |
| UI 组件依赖 | TipTap（编辑器）`^2.11.5`、Monaco Editor `^0.52.2`、`pdfjs-dist ^4.10.38`、`diff ^5.2.0` | `package.json` dependencies |
| 桌面框架 | **Tauri 2**（`@tauri-apps/cli ^2.12.6`、`@tauri-apps/api ^2.1.1`） | `package.json`、`apps/desktop/package.json` |
| 工作区组织 | npm workspaces（`apps/*`、`packages/*`） | `package.json` |

### 2.2 后端

| 项 | 版本/说明 | 来源 |
|---|---|---|
| 后端语言 | **Python** | 仓库实现语言 |
| Python 版本要求 | **3.12**（运行环境实测 `3.12.14`，win32 AMD64） | `runtime/requirements-desktop.txt` 头注、`.venv` 实测 |
| Web/HTTP 后端 | 基于 Python 标准库 `http.server.ThreadingHTTPServer`（`BaseHTTPRequestHandler`）自建 Sidecar | `runtime/sidecar/server.py`（`ThreadingHTTPServer`） |
| 相关依赖 | `fastapi==0.135.0`、`starlette==1.10.0`、`uvicorn==0.40.0`、`sse-starlette==3.6.0`（锁定于依赖清单，Sidecar 主路由为标准库实现） | `requirements.lock.txt`、`runtime/requirements-desktop.txt` |
| 模型调用 | **LiteLLM 1.105.7**、`openai==2.54.0` | `requirements.lock.txt` |
| Agent 运行时 | **OpenHands SDK**（`openhands-sdk==1.60.1`、`openhands-tools==1.60.1`） | `requirements.lock.txt` |
| MCP | `mcp==1.30.0`、`fastmcp==3.4.11`、`fastmcp-slim==3.4.11` | `requirements.lock.txt` |
| 研究流程 | LangGraph（`langgraph==1.2.20` 等） | `requirements.lock.txt` |

### 2.3 数据库与文档

| 项 | 版本/说明 | 来源 |
|---|---|---|
| 本地数据库 | **SQLite**（WAL 模式、外键开启、多线程连接） | `runtime/sidecar/store.py` |
| 文档导出 | **python-docx 1.2.0** | `requirements.lock.txt` |
| PDF 解析 | **pypdf 6.21.4** | `requirements.lock.txt` |
| PDF 前端预览 | **pdfjs-dist ^4.10.38** | `package.json` |
| 测试数据生成（PDF 测试样本） | **reportlab 5.1.0** | `requirements.lock.txt` |

### 2.4 模型接入方式与 API Provider

| 项 | 说明 | 来源 |
|---|---|---|
| API Provider | **DeepSeek 官方 API**，Base URL `https://api.deepseek.com` | `runtime/llm_provider.py`（`DEEPSEEK_BASE_URL`） |
| 默认模型 | **`deepseek-flash`** | `runtime/llm_provider.py`（`DEEPSEEK_MODEL`） |
| 凭据环境变量 | `DEEPSEEK_API_KEY` | `runtime/llm_provider.py`（`DEEPSEEK_KEY_ENV`） |
| 模型名映射 | LiteLLM 前缀：`deepseek-flash` → `openai/deepseek-flash` | `runtime/llm_provider.py::litellm_model` |
| 可配置 Provider | 代码白名单支持 `deepseek / openai / openai-compatible / qwen / glm / anthropic / gemini`（未配置时回落 `deepseek`） | `server.py::_provider` |
| 配置覆盖环境变量 | `RF_LLM_PROVIDER`、`RF_LLM_BASE_URL`、`RF_LLM_MODEL`、`RF_LLM_KEY_ENV`（操作者覆盖） | `server.py::_provider_factory` |
| **重要说明** | **当前生产实际使用 DeepSeek 官方 API。**历史 Ark（火山引擎）凭据曾被保留但**未被使用**；默认路由不回退 Ark。废弃或未启用的 Provider 不视为当前生产能力。 | RC4 验收报告、`runtime/llm_provider.py` |

### 2.5 通信协议

| 项 | 说明 | 来源 |
|---|---|---|
| 后端通信 | HTTP/JSON，`/v1/*` 路由 | `runtime/sidecar/server.py` |
| 实时事件 | **SSE（Server-Sent Events）**，`Content-Type: text/event-stream`，路径 `GET /v1/stream?task=<id>&since=<seq>` | `server.py::_stream` |
| 事件契约 | **`rf.task.event.v1`**（事件按 `(task_id, run_id, seq)` 主键，支持断点续接） | `store.py::SCHEMA` |
| 桌面通信 | Tauri IPC，命令经 Sidecar HTTP 转发 | `apps/desktop/src-tauri/src/lib.rs`、`apps/desktop/src/client.ts` |

### 2.6 PDF 解析依赖与限制

- **解析引擎**：`pypdf.PdfReader`（真实 PDF 文本层解析）。
- **限制**（`runtime/thesis/pdf.py`）：`MAX_PDF_BYTES = 64 MiB`、`MAX_PAGES = 400`、`MAX_CHARS_PER_PAGE = 20_000`、`MAX_TABLES = 40`；拒绝非 `%PDF` 头文件与加密 PDF。
- **OCR 状态**：**PARTIAL**。当前环境**缺少** `pytesseract` / `pdf2image` / `pdfplumber` / `fitz`（PyMuPDF）等 OCR 依赖，真实 OCR **未完成**。扫描件检测已实现（图片 XObject），但**不假定**已成功提取文字；若未来实现 OCR，结果将以 `extraction_method='ocr'` 落库，与原生文本严格区分。

### 2.7 测试框架与启动方式

| 项 | 说明 | 来源 |
|---|---|---|
| 测试框架 | **pytest 8.4.2** | `pytest.ini`、`.venv` 实测 |
| 测试路径 | `testpaths = tests`；`addopts = -p no:cacheprovider -p no:tmpdir` | `pytest.ini` |
| 标记 | `realnetwork`（调用真实 Crossref/OpenAlex，不可达时按 BLOCKED 跳过） | `pytest.ini` |
| 前端校验 | `npm run typecheck`（对 desktop 与 web 两套 tsconfig 执行 `tsc --noEmit`） | `package.json` scripts |
| 启动方式 | Sidecar 进程承载后端；桌面壳通过 Tauri 命令启动/转发；研究流程与命令经 Sidecar 路由触发 | `runtime/sidecar/__main__.py`、`server.py` |

---

## 3. Harness 核心执行机制

本节说明**已实现**的执行链路。凡属于**规划中或未完成**的能力，均明确标注。

### 3.1 用户输入如何创建科研任务

**链路**（`runtime/harness/conversation.py`、`runtime/harness/orchestrator.py`）：

1. 客户端创建会话 `POST /v1/conversations`（`store.add_conversation`）。
2. 用户发送研究目标 `POST /v1/conversations/<id>/messages` → `ConversationService.send_message`。
3. 系统先落库用户消息，再调用 **Harness Orchestrator**：
   - 解析 Provider 配置并校验密钥存在（`config.require_key()`，缺失即报错，不静默降级）。
   - 以系统提示词 + 用户目标调用**真实模型**，要求返回结构化 JSON（项目名、研究方向、学科、学位层次、任务数组）。
   - 对模型返回做**尽力 JSON 解析**（去除 markdown 围栏、提取首个 `{...}` 块）。
4. 计划以 `meta.plan` 存入助手消息，返回 `status=plan_ready`，**供用户预览，尚未创建项目**。

**关键设计**：规划阶段**不直接创建项目**，采用「先生成计划 → 用户确认 → 再创建」的两步确认，避免未经确认产生副作用。

### 3.2 如何创建 Session（会话）与项目

- **会话（Session/Conversation）**：`ConversationService.create_conversation` 落库 `conversations` 表（v6 迁移引入），可选关联 `project_id`。
- **项目与任务创建**：用户确认计划 `POST /v1/conversations/<id>/confirm` → `confirm_plan`：
  1. 生成项目 slug，在**项目根目录**下创建唯一项目工作区目录（`{slug}-{random}`，校验不逃逸项目根）。
  2. `store.add_project` 落库项目。
  3. 按计划任务逐个 `store.add_task` 创建研究任务（`kind='research'`），记录 `agent` 与 `dependsOn`。
  4. 返回 `status=created`，并写确认消息。

### 3.3 Agent 如何规划任务

- **Harness Orchestrator** 负责把自然语言目标规划为任务列表（含 `agent` 与 `dependsOn`）。
- **Research Director**（`dag_scheduler.py::ResearchDirector.plan_dag`）在 DAG 场景下把目标规划为 **DagNode 列表**，经 `HarnessOrchestrator` 生成计划后转换为节点。
- **任务计划**中的每个任务须声明**至少一个具体产物文件名**（`outputs`），用于后续严格验证。

### 3.4 DAG 如何组织任务依赖

`runtime/harness/dag_scheduler.py`：

- 节点状态：`pending / ready / running / waiting_dependency / retrying / completed / failed / cancelled / interrupted`；终态集合 `TERMINAL_STATES = {completed, failed, cancelled, interrupted}`。
- **依赖门控**：调度循环中，节点若依赖未全部 `completed`，则置为 `waiting_dependency` 不派发；上游 `failed` 时，下游节点置为 **`DependencyFailed`**（永不派发）。
- **校验**：`validate(nodes)` 在启动前校验图的合法性（有向无环、依赖闭合等）。
- **持久化**：每个节点与 DAG 运行落库（`dag_runs` / `dag_nodes`），状态、产物、错误信息均持久化。

### 3.5 多 Agent 如何并行执行

- 依赖均满足的节点在**同调度循环内并发派发**，每个节点是一次**真实的 `AgentRunner.start()`** 调用。
- 每个节点拥有**独立私有工作目录**（`<project>/workspace/agents/<agent>/<node>`），上游上下文以只读共享目录形式提供。
- **真实并行证据**：RC5 验收记录中，文献/方法/数据三个节点**同秒并发派发**（`dispatched_at` 一致），确认为真实并行而非顺序执行。

### 3.6 Agent 如何调用文件和终端工具

- Agent 循环由 **OpenHands SDK** 驱动（`runtime/adapters/openhands/adapter.py`，是**唯一导入 `openhands`** 的模块）。
- 工具事件映射为 `tool.started / tool.finished / tool.error / approval.*` 等统一事件。
- 本地进程执行由 `runtime/harness/executor.py` 承担：启动进程、采集 stdout/stderr、超时与取消时**终止整棵进程树**并核验后代进程已消失。
- **策略约束**（`runtime/harness/policy.py`）：
  - 命令必须以**白名单程序**开头（默认 `python / python3 / py`）；
  - **通用 shell 永远不作为可批准命令**（`cmd/powershell/bash/sh/...` 列入 `FORBIDDEN_PROGRAMS`）；
  - 所有路径必须解析在**项目根目录内**，防止 `..`、换盘、软链接逃逸。
- **非白名单命令不直接拒绝**，而是转为**审批请求**，由人工一次性授权。

### 3.7 如何通过 SSE 返回执行事件

- 事件统一以 `rf.task.event.v1` 契约写入 `events` 表（主键 `(task_id, run_id, seq)`）。
- 客户端通过 `GET /v1/stream?task=<id>&since=<seq>` 订阅；服务端按序号续接，无事件时发送 keep-alive，任务达终态且无活跃事件时结束流。
- OpenHands SDK 原始事件经 `events.py::map_event` 映射为统一契约；无法映射的事件记入 `DROPPED_EVENT_TYPES` 并附原因。

### 3.8 任务失败如何传播

- **Agent 循环层**：SDK 对运行上限类结果（如 `MaxIterationsReached`）**不抛异常**，仅以 `execution_status == error` 暴露；`adapter.py::run_prompt` 在 `error/stuck/running` 时抛 `AgentTurnFailed`，携带原始 `code/detail`，**杜绝失败被当作完成**。
- **DAG 层**：节点失败记录 `error_type / error_classification / error_traceback`；按重试策略重试（重试把节点置回 `READY` 交调度循环重新派发），重试耗尽置 `failed`。
- **依赖层**：上游失败 → 下游置 `DependencyFailed`。
- **终态事件**：`_finish()` 全成功发 `dag.completed`；部分失败发 `partial` 且发 `dag.failed`；全失败发 `failed` 且发 `dag.failed`。
- **存储层终态不可变**：`store.set_task_state` 与 `set_dag_run_state` 拒绝把终态改写为其他状态（`failed/interrupted/cancelled -> completed` 一律拒绝并抛 `StoreError`）。

### 3.9 如何暂停、中断和恢复

- **取消**：`AgentRunner.cancel(run_id)` 触发取消事件，终止 Agent 进程树并核验。
- **恢复/对账**：Sidecar 启动时执行 `recover_dags` / `recover_interrupted`，**仅把非终态节点/任务置为 `interrupted`**，**终态节点/任务保持原状，绝不复活**。
- **孤儿运行对账**：重启后把遗留的运行置为 `interrupted`（RC5 已验证）。
- **研究流程暂停/恢复**：LangGraph 阶段流程（`runtime/research/workflow.py`）以 `interrupt` 等待人工决策，`runner.resume_workflow` 按 `approve/reject` 恢复。

### 3.10 如何持久化任务状态

- 任务/运行/事件/产物/审批、DAG 运行/节点、证据图等全部落 **SQLite**（`runtime/sidecar/store.py`）。
- 迁移机制：`schema_migrations` 表记录已应用版本；`migrate(to=...)` 逐版本应用，**每版本显式 `BEGIN` 事务**，失败整版本回滚；支持上/下滚动；幂等。
- 当前 **Schema 版本 v13**（详见第 7 节）。

### 3.11 已实现 vs 未完成（明确区分）

| 能力 | 状态 | 说明 |
|---|---|---|
| 目标解析 / 会话 / 项目创建 | **已实现** | 真实模型调用 + 真实落库 |
| DAG 依赖门控 / 并行调度 | **已实现** | 真实并行，依赖门控生效 |
| 工具调用 / 审批门 | **已实现** | 白名单 + 审批请求 |
| SSE 事件流 | **已实现** | 断点续接 |
| 失败传播 / 终态不可变 | **已实现** | 存储层强制 |
| 上下文隔离 / 恢复 | **已实现** | 私有工作目录 + 终态不复活 |
| **完整真实模型 E2E happy-path** | **PARTIAL** | 曾因账户余额耗尽未跑完（RC5.1） |
| **多 Agent 自动审稿** | **PLANNED** | RC6.5，未实施 |
| **研究质量评价** | **PLANNED** | RC6.6，未实施 |

---

## 4. Agent 设计

### 4.1 Agent Registry 结构

`runtime/harness/agent_registry.py` 定义 `AgentDefinition`，每个 Agent 声明：

- `id / name / role`
- `system_instructions`（系统指令，映射为 Agent 系统提示）
- `supported_tasks`（支持任务）
- `allowed_tools`（允许工具）
- `model_preference`（模型偏好，当前均指向 `deepseek-flash`）
- `input_schema / output_schema`（输入/输出 schema）
- `execution_policy`（`single_turn` / `tool_loop`）
- `timeout_seconds`、`retry_policy`（超时与重试策略）
- `default_outputs`（默认产物文件名，DAG 据此做严格验证）

### 4.2 已注册 Agent 核验表

下表为**实际注册表**中存在的 10 个 Agent。**注册表存在定义不等于已具备完整端到端能力**；实现状态与验证情况如下：

| Agent | 负责任务 | 实现状态 | 验证情况 |
|---|---|---|---|
| Research Planner (`research-planner`) | 把自然语言研究目标转为可执行研究计划 | **已注册、可执行** | RC4 记录 Orchestrator 自动规划通过；真实模型规划链路已验证 |
| Literature Agent (`literature-agent`) | 查找、整理、综述学术文献 | **已注册、可执行** | RC4 真实执行产出 `literature_review.md`；RC5 真实并行执行通过 |
| Research Gap Agent (`research-gap-agent`) | 从文献综述识别并排序研究空白 | **已注册** | 注册定义存在；**独立真实端到端验证证据不足 → NOT VERIFIED** |
| Methodology Agent (`methodology-agent`) | 设计可行的研究方法 | **已注册、可执行** | RC4 真实执行产出 `methodology.md`（clean completed） |
| Outline Agent (`outline-agent`) | 生成论文大纲结构 | **已注册** | 注册定义存在；**独立真实端到端验证证据不足 → NOT VERIFIED** |
| Writing Agent (`writing-agent`) | 按大纲撰写学术章节文本 | **已注册、可执行** | RC4 真实执行产出 `abstract.md` / `outline.md`；RC5 依赖门控后派发通过 |
| Citation Agent (`citation-agent`) | 校验引文与参考文献一致性并输出报告 | **已注册** | 注册定义存在；**独立真实端到端验证证据不足 → NOT VERIFIED** |
| Reviewer Agent (`reviewer-agent`) | 审稿（逻辑、证据、结构、语言） | **已注册** | 注册定义存在；**独立真实端到端验证证据不足 → NOT VERIFIED** |
| Data Agent (`data-agent`) | 规划所需数据与校验规则 | **已注册、可执行** | RC5 真实并行执行通过 |
| Formatting Agent (`formatting-agent`) | 产出格式规范与检查清单 | **已注册** | 注册定义存在；**独立真实端到端验证证据不足 → NOT VERIFIED** |

> **口径说明**：RC4/RC5 的验收证据集中覆盖了 Literature / Methodology / Writing / Data / Planner 等在真实 DAG 中被派发的 Agent；其余 Agent 在注册表中**有完整定义与 schema**，但**缺少在真实模型下被独立端到端执行的记录**，故如实标记 **NOT VERIFIED**，不宣称其已具备完整能力。

### 4.3 Agent 产物与隔离

- 每个 Agent 的**默认产物文件**在 DAG 计划阶段被提取为节点的 `expected_output_files`（`_node_expected_outputs`）。
- Agent 执行后，`_detect_output_file` **仅在节点私有工作目录内**按声明文件名**精确验证**：缺失→`OutputMissing`；空/占位→`OutputInvalid`；**无「最大文件」回退**；不接受其他 Agent 目录或项目根文件（防冒用）。
- 验证通过后写 `output_file / output_sha256 / output_bytes`；缺失/无效发 `artifact.missing / artifact.rejected`，通过发 `artifact.registered`。

---

## 5. Provider Gateway（多模型接入）

### 5.1 设计

Provider 网关负责把「模型配置、密钥、调用、测试」收敛到**单一入口**，UI 不直接接触模型与密钥。

- **配置优先级**（`server.py::_provider_factory`）：
  1. 显式 `RF_LLM_*` 环境变量（操作者覆盖）；
  2. Sidecar 存储的 DPAPI 保护配置（经 `/v1/provider` 写入的 `llm.provider / llm.base_url / llm.model / llm.key_env`）；
  3. DSH 凭据文件作为**开发回退**。
- **模型调用链**：`resolve_provider()` → `ProviderConfig` → `litellm.completion(model=litellm_model(config), api_key, api_base)`。所有模型调用（Orchestrator、Thesis、Agent）复用**同一套 provider 链**，不引入第二套模型客户端。

### 5.2 API Key 安全存储

- **Windows DPAPI**（`CryptProtectData`）加密存储，密文**绑定当前 Windows 账户与机器**，其他账户在 OS 层即解密失败（`runtime/security/secrets.py`）。
- **绝不回显明文**：`/v1/provider` 仅返回 `keyPresent / keySource / keyPrefix / keyLength` 等**脱敏**字段；`ProviderConfig.describe()` 为可安全落日志/证据的掩码结构。
- **日志与事件脱敏**：执行器 `sanitized_env()` 过滤凭据类环境变量；审计/事件**不包含任何凭据**。

### 5.3 Provider 配置与连接测试

- `POST /v1/provider`：保存 provider/baseUrl/model/keyEnv/apiKey（provider 不在白名单则 400）。
- `POST /v1/provider/test`：以真实 `litellm.completion` 发起一次最小真实请求，返回 `ok`、耗时、回复与脱敏状态。
- `GET /v1/provider`：返回脱敏的当前配置状态。

### 5.4 Token 使用记录与成本

- **Token 用量**：Agent 运行通过 `token.usage` 事件记录真实 token 用量（prompt/completion/total/cached/reasoning）。
- **请求级审计**（RC5.1 成本防护，Schema v11）：`costguard/guarded_llm.py` 是**模型请求唯一出口**，逐请求：
  1. 发送前按消息与已验证单价**估算成本**；
  2. 预留日/任务预算，超限拒绝（金额模式）或达 token 上限拒绝（token 模式）；
  3. 放行真实调用；
  4. 按实际结果**结算**；
  5. 同时执行既有 `ResourceBudget` token 上限；
  6. 写**一条请求级审计行**。
- **审计表**：`llm_call_log`（含 request_id/trace_id/task_id/dag_id/agent_name/provider/model/input/output/cached tokens/估算与实际成本/延迟/http_status/重试/状态/原因）、`budget_ledger`、`budget_state`。
- **价格诚实**：无价格映射时成本记为 **unknown（NULL）**，**不伪造为 0**。

### 5.5 模型错误处理

- 密钥缺失 → `ProviderError`，调用方转为明确错误，不静默降级。
- SDK 运行上限类错误 → `AgentTurnFailed`（携带原始 code/detail），不当作成功。
- 模型调用异常 → `OrchestratorError` / 明确的失败事件，如实记录。
- Provider 测试失败 → 返回 `ok=false` + 异常类型/信息（不崩溃）。

### 5.6 当前实际验证过的模型

| 项 | 值 |
|---|---|
| 生产使用 | **DeepSeek 官方 API**，`https://api.deepseek.com`，模型 `deepseek-flash` |
| 真实验证 | RC1（真实 HTTP 200、真实 token）、RC4（真实执行、流式）、RC5/RC5.1（真实并行 DAG） |
| 已登记可选 | `deepseek-v4-pro`（RC4 记录为已登记可选） |
| 未启用/废弃 | Ark / 豆包兜底**未启用**；默认路由不回退 Ark |
| **其他 Provider** | 白名单代码存在，但**当前无真实可用凭据与验证记录 → NOT VERIFIED**，不作为当前生产能力 |

---

## 6. 学术证据系统（RC6 专项）

这是本项目的**重要差异化能力**。三个子系统均**只记录调用方提供的真实证明**，不调用 LLM、不虚构 DOI/页码/作者/引文。

### 6.1 Evidence Graph（证据图）

**代码**：`runtime/thesis/evidence_graph.py`，持久化于 Schema v12 表。

**六类实体**：

| 实体 | 说明 |
|---|---|
| **Claim（论点）** | 需要证据支撑的论断，含稳定 `claim_id`、置信度、创建时间/来源 |
| **Evidence（证据）** | 支撑/反驳论点的原文片段，含 `exact_text`（原文）、`quote_sha256`、置信度 |
| **Source（来源）** | 原始文献，含 title/authors/doi/url/year 及 **doi_verification**（DOI 核验状态）与 doi 来源 |
| **Citation（引用）** | 论点与来源之间的引用关系 |
| **Locator（定位器）** | 证据的强类型定位：`page / section / paragraph / table / figure` |
| **Verification（验证）** | 验证记录，含状态、方法、明细、验证者；**append-only 历史** |

**实体关系（有向边，方向与类型明确，存于专用边表）**：

```mermaid
flowchart LR
    Claim["Claim 论点"]
    Evidence["Evidence 证据"]
    Source["Source 来源"]
    Citation["Citation 引用"]
    Locator["Locator 定位器"]
    Verification["Verification 验证"]

    Claim -- "supported_by (support/contradict/partial_support/uncertain)" --> Evidence
    Evidence -- "extracted_from" --> Source
    Evidence -- "located_at" --> Locator
    Claim -- "cites" --> Citation
    Citation -.-> Source
    Verification -- "verifies" --> Claim
    Verification -- "verifies" --> Evidence
```

**完整溯源链路**：`Claim → Evidence → Source → Locator`（及 `Citation`、`Verification`）。`trace_claim_to_source()` 可输出完整可追溯链（含 `fullyTraced` 布尔，需来源经核验才为真）。

**关键设计约束**：

- **置信度与验证状态分列存储**，不合并。
- **验证绝不自我声明**：`verify_evidence` 对 `verified` 施加硬约束，违反即抛 `VerificationError`：
  1. 方法须在 `REAL_VERIFICATION_METHODS`（`crossref_doi / openalex_doi / quote_present / page_check / manual_review`）内，`self_declared` 被拒绝；
  2. 证据须 `link_evidence_source`，无原始文献不得 `verified`；
  3. 无 locator 须显式标记 `partially_verified` + locator gap；
  4. DOI 方法要求所连 Source 的 `doi_verification='verified'`；
  5. `quote_present` 需原文真实包含引文，`page_check` 需真实页码。
- **五状态**：`unverified / partially_verified / verified / contradicted / unverifiable`。论点状态由**已存验证记录推导**（`claim_verification_status`），不采信自声明字段。
- **旧数据回填**：RC6.1 前的 `EvidenceLedger`（JSON 存于 `thesis_documents`）在迁移/启动时回填，原始 body 原样留档于 `legacy_evidence_claims` 并标记 `mapped`/`unmapped`，**绝不静默丢弃**；回填行 DOI 一律 `unverified`，**不伪造为已验证**。

### 6.2 Literature Verification（文献真实性核验）

**代码**：`runtime/thesis/literature_verify.py`（对接 `literature.py` 的真实请求与 Provenance）。

**数据源与接口**：

| 数据源 | 接口 | 用途 |
|---|---|---|
| **Crossref（优先）** | `GET /works/{doi}` | DOI 精确查询、字段比对 |
| **OpenAlex（第二来源）** | `GET /works/https://doi.org/{doi}` | 交叉验证、冲突检测 |

**核验能力**：DOI 精确查询、标题相似度比对（阈值 `TITLE_MATCH_THRESHOLD=0.72`）、作者匹配（去序/大小写/分隔符归一后包含式）、发表年份匹配、期刊/出版物匹配、DOI 与标题交叉验证。

**六种验证状态**：

| 状态 | 触发条件 |
|---|---|
| `VERIFIED` | 可达注册机构确认记录存在且**所有提供字段匹配** |
| `PARTIALLY_VERIFIED` | 记录存在但部分声称字段不匹配 |
| `METADATA_CONFLICT` | 同一标识在可达机构间解析到**不同作品**（标题不一致） |
| `NOT_FOUND` | 可达机构明确无此记录（404/空结果） |
| `UNVERIFIABLE` | 无 DOI 可精确查询，或无可比对字段 |
| `SOURCE_UNAVAILABLE` | 注册机构无法访问（超时/5xx/限流 429/传输失败） |

**强制不变量**：

1. **网络失败 ≠ 文献不存在**：`SourceUnavailable` 与 `RecordNotFound` 严格分离；「一源确认无记录 + 另一源不可达」判 `SOURCE_UNAVAILABLE`（不可判定），不判 `NOT_FOUND`。
2. **不凭模型/摘要标 VERIFIED**：`VERIFIED` 必须有真实注册响应且字段匹配；仅接受映射到真实验证方法（`crossref_doi/openalex_doi`）的 provider 才能产生 `verified` 记录，`model_memory` 等无法升级 DOI 核验。
3. **跨机构冲突语义**：仅标题/DOI 不一致才判 `METADATA_CONFLICT`；作者/期刊写法差异属正常收录差异，不判冲突。

**验证历史与 Provenance**：

- `record_verification()` 将结果写入 `EvidenceGraphService.verify_evidence()`，保存**数据来源（provider + 每源 Provenance）、核验时间、匹配/不匹配字段、每字段明细、注册/声称原始元数据、每源响应状态**。
- 验证记录 **append-only**，重复核验累积多条，不覆盖。
- `set_source_doi_verification()` **只升级、不降级**：未核验结果不会把已核验 DOI 改回未核验，也不会把未核验 DOI 标为已核验。

### 6.3 PDF Evidence Extraction（PDF 证据提取）

**代码**：`runtime/thesis/pdf_extractor.py`（复用 `pdf.py::parse_pdf`）。

**能力**：

- **PDF 导入与解析**：真实 `pypdf.PdfReader` 解析，保留 `parse_pdf` 的每页独立文本、段落锚点、`find()` 回查、`sha256(原始字节)` 文档哈希。
- **按页提取文本**：`analyze_document()` 读取元数据（title/author/creation_date 等）、逐页文本、章节/标题识别、印刷页码探测、图片 XObject 扫描件检测。
- **原文片段提取**：`extract_evidence()` 通过 `quote_present()` 把 `exact_text` **锚定到具体页面**，**拒绝**模型凭空生成的、不在页面上的文本（拒绝伪造原文）。
- **双重哈希**：**文档 SHA256**（原始 PDF 字节）与**证据文本 SHA256**（`quote_sha256` / `text_hash`）。
- **Locator 页码关联**：`kind='page'` 定位器，`page` 与物理页一致，附 `section`/`ref`。
- **Evidence Graph 持久化**：`PDFEvidenceExtractor.import_evidence()` 幂等写入 Source（`kind='pdf'`，按文档哈希识别）+ Evidence + Locator + Claim 关系，整体包裹在**单个事务**中，失败回滚；按文档哈希复用 Source、按 `(source, text_hash)` 去重。

**物理页与印刷页严格区分**：

- `page_number` 恒为**物理页**（1 基）；
- `printed_page_number` **仅当页面出现独立页码行时**才赋值，否则为 `None` 并**显式标记不可用**，**绝不把物理页码冒充印刷页码**。

**PARTIAL 项（明确声明）**：

| 能力 | 状态 | 说明 |
|---|---|---|
| **真实 OCR** | **PARTIAL** | OCR 依赖（`pytesseract`/`pdf2image`/`pdfplumber`/`fitz`）**缺失**；扫描件检测已实现但**不假定**已提取文字；真实 OCR **未完成**。未来实现将以 `extraction_method='ocr'` 落库，与原生文本严格区分 |
| **复杂版面（表格/图注）** | **PARTIAL** | 沿用 `pdf.py` 启发式（输出 confidence），**不冒充精确**；图注识别能力有限 |
| **印刷页码识别** | **PARTIAL** | 仅在页面出现独立页码行时可靠识别，否则标记不可用，**不臆造** |

---

## 7. 数据库设计

### 7.1 持久化层概述

- **数据库**：本地 **SQLite**，`runtime/sidecar/store.py`。
- **连接策略**：`PRAGMA journal_mode=WAL`、`PRAGMA foreign_keys=ON`、`PRAGMA busy_timeout=5000`；每线程独立连接，写操作加锁。
- **完整性保护**：启动时 `PRAGMA quick_check`，损坏库**拒绝启动**而非覆盖为空历史。
- **事件契约**：`SCHEMA = "rf.task.event.v1"`。
- **备份**：`backup()` 提供运行中一致快照。

### 7.2 迁移机制与版本

- **迁移表**：`schema_migrations(version, applied_at)`，逐版本应用。
- **原子性**：每版本**显式 `BEGIN`** 事务，失败整版本回滚（RC6.1 修复了原 `with conn:` 对 DDL 不回滚的缺陷）。
- **幂等**：`CREATE IF NOT EXISTS`，重复启动/重复 `migrate()` 为 no-op。
- **上下滚动**：`migrate(to=...)` 支持应用与回退。
- **当前真实 Schema 版本：v13**（`store.py::SCHEMA_VERSION = 13`）。

### 7.3 版本与各迁移内容（以实际迁移代码核验为准）

| 版本 | 归属阶段 | 迁移内容 |
|---|---|---|
| v1 | 基线 | `run_history`、`audit` |
| v2 | Harness 基础 | `projects`、`tasks`、`runs`、`events`、`artifacts`、`approvals`、`settings` |
| v3 | 执行细节 | `runs` 增加 `timeout_seconds / duration_ms / stdout / stderr` |
| v4 | 扩展 | `extensions` 表 |
| v5 | 论文工作台 | `thesis_projects`、`thesis_chapters`、`thesis_documents` |
| v6 | 对话 | `conversations`、`conversation_messages` |
| v7 | DAG / 定价 | `dag_runs`、`dag_nodes`、`model_pricing` |
| v8 | DAG 协调 | `dag_runs.coord_task_id` |
| v9 | DAG 产物 | `dag_nodes.output_file` |
| v10 | 产物完整性 | `dag_nodes` 增加 `expected_output_files / output_sha256 / output_bytes / work_dir / error_type / error_classification / error_traceback`；`dag_runs.manifest_path` |
| **v11** | **RC5.1 成本防护** | **`llm_call_log`、`budget_ledger`、`budget_state`**（成本防护相关数据） |
| **v12** | **RC6.1 Evidence Graph** | **`evidence_claims`、`evidence_sources`、`evidence_segments`、`evidence_locators`、`evidence_citations`、`evidence_claim_evidence`、`evidence_evidence_source`、`evidence_evidence_locator`、`evidence_verifications`、`legacy_evidence_claims`** + 索引 |
| **v13** | **RC6.3** | **`evidence_segments.extensions`、`evidence_sources.extensions`** 两个 JSON 列（PDF 提取元数据：method、printed page、paragraph index 等） |

> **版本关系核验结论**：任务书所述 **v11=RC5.1 成本防护、v12=RC6.1 Evidence Graph、v13=RC6.3 扩展字段**，经对 `store.py::MIGRATIONS` 实际解析**完全吻合**。
> **RC6.1 版本偏差说明**：RC6.1 任务书字面要求证据图为 v11，但**迁移前真实 v11 已被 RC5.1 成本防护表占用**。为**不破坏既有 RC1–RC5.1 工作**，证据图按**纯增量 v12** 落地。此为**有意为之的偏差**，已由 RC6.1 验收报告明确声明。

### 7.4 核心业务表与数据关系

**实体关系图（ER）**：

```mermaid
erDiagram
    projects ||--o{ tasks : "has"
    projects ||--o{ dag_runs : "has"
    tasks ||--o{ runs : "attempts"
    tasks ||--o{ events : "emits"
    dag_runs ||--o{ dag_nodes : "owns"
    dag_nodes ||--o{ events : "emits"
    runs ||--o{ events : "emits"
    conversations ||--o{ conversation_messages : "contains"
    conversations ||--o| projects : "links"

    evidence_claims ||--o{ evidence_claim_evidence : "supported_by"
    evidence_segments ||--o{ evidence_claim_evidence : "edge"
    evidence_segments ||--o{ evidence_evidence_source : "extracted_from"
    evidence_sources ||--o{ evidence_evidence_source : "source"
    evidence_segments ||--o{ evidence_evidence_locator : "located_at"
    evidence_locators ||--o{ evidence_evidence_locator : "locator"
    evidence_claims ||--o{ evidence_citations : "cites"
    evidence_claims ||--o{ evidence_verifications : "verified_by"
    evidence_segments ||--o{ evidence_verifications : "verified_by"
    evidence_sources ||--o{ legacy_evidence_claims : "archived"
```

**按功能分组的核心表**：

| 分组 | 表 | 作用 |
|---|---|---|
| 会话/任务/DAG | `conversations`、`conversation_messages`、`projects`、`tasks`、`runs`、`events`、`artifacts`、`approvals`、`dag_runs`、`dag_nodes` | 会话、任务、运行、DAG 调度、事件流、产物、审批 |
| Agent 执行记录 | `tasks`(kind=agent)、`runs`、`events`、`dag_nodes`（含 `output_file/output_sha256/error_type` 等） | 记录 Agent 节点执行、产物与错误 |
| Token 与成本 | `llm_call_log`、`budget_ledger`、`budget_state`、`model_pricing` | 逐请求审计、预算账本、日预算状态、模型定价 |
| 论文工作台 | `thesis_projects`、`thesis_chapters`、`thesis_documents` | 论文项目、章节、文档（含 claim/record 等 JSON body） |
| **Evidence Graph** | `evidence_claims`、`evidence_sources`、`evidence_segments`、`evidence_locators`、`evidence_citations`、`evidence_claim_evidence`、`evidence_evidence_source`、`evidence_evidence_locator` | 六类实体与边 |
| **Literature Verification** | `evidence_verifications`（写入既有验证表，无新迁移） | 验证记录（append-only 历史） |
| **PDF Evidence 扩展** | `evidence_segments.extensions`、`evidence_sources.extensions`（v13） | 提取方法、印刷页、段落索引等 JSON |
| 其他 | `run_history`、`audit`、`settings`、`extensions` | 运行历史、审计、设置、扩展 |

### 7.5 数据关系要点

- `projects` 为顶层容器，`tasks`/`dag_runs` 均隶属项目；任务的 `runs` 记录多次尝试（`UNIQUE(task_id, attempt)`）。
- `events` 以 `(task_id, run_id, seq)` 为主键，保证客户端可按 `since` 序号做**无空洞续接**。
- DAG 节点 `dag_nodes` 通过 `output_file/output_sha256/output_bytes` 记录**严格验证后的产物**，通过 `error_type/error_classification/error_traceback` 记录失败。
- 证据图通过**专用边表**表达方向与类型，`confidence` 与验证状态**分列**。

---

## 8. 核心模块调用关系

### 8.1 请求主链路

```mermaid
sequenceDiagram
    participant U as UI/客户端
    participant S as Sidecar (server.py)
    participant C as ConversationService
    participant O as HarnessOrchestrator
    participant L as LLM Provider
    participant DB as SQLite Store

    U->>S: POST /v1/conversations/<id>/messages
    S->>C: send_message(goal)
    C->>DB: add_conversation_message(user)
    C->>O: plan(goal)
    O->>L: litellm.completion (真实模型)
    L-->>O: 结构化计划 JSON
    O-->>C: ProjectPlan
    C->>DB: add_conversation_message(assistant, meta.plan)
    C-->>U: status=plan_ready (预览)
    U->>S: POST /v1/conversations/<id>/confirm
    S->>C: confirm_plan(plan)
    C->>DB: add_project + add_task(s)
    C-->>U: status=created
```

### 8.2 DAG 执行链路

```mermaid
sequenceDiagram
    participant R as Research 路由
    participant RD as Research Director
    participant D as DagScheduler
    participant AG as AgentRunner
    participant OH as OpenHands Adapter
    participant M as LLM
    participant T as 工具/执行器
    participant DB as SQLite
    participant SSE as SSE 流

    R->>RD: start_run / plan_dag(goal)
    RD->>D: start_run(project, goal, nodes)
    D->>DB: add_dag_run + upsert_dag_node
    D->>D: 调度循环（依赖门控 + 并发派发）
    loop 每个就绪节点
        D->>AG: start(... dag_id, agent_name, work_dir, expected_outputs)
        AG->>DB: add_task + add_run
        AG->>OH: run_prompt (Agent 循环)
        OH->>M: 模型调用（经 costguard）
        OH->>T: 工具调用（白名单 + 审批门）
        OH-->>DB: 事件 rf.task.event.v1
        DB-->>SSE: 推送事件
    end
    D->>D: _detect_output_file（严格验证产物）
    D->>DB: 写 output_file/sha256 或 error_*
    D->>DB: _finish → dag.completed/partial/failed
```

### 8.3 证据链路

```mermaid
flowchart LR
    A["文献 DOI / PDF 原文"] --> B["Crossref / OpenAlex 核验"]
    A --> C["pypdf 解析"]
    B --> D["LiteratureVerifier<br/>六状态"]
    C --> E["原文锚定 quote_present"]
    D --> F["EvidenceGraphService"]
    E --> F
    F --> G["SQLite v12/v13 证据表"]
    G --> H["trace_claim_to_source<br/>完整溯源链"]
```

---

## 9. 未核实内容汇总

以下内容在本次审计中**无法从代码、配置或测试证据充分核实**，如实标记，不臆断：

| 内容 | 标记 | 说明 |
|---|---|---|
| Research Gap / Outline / Citation / Reviewer / Formatting 五个 Agent 的独立真实端到端执行 | **NOT VERIFIED** | 注册表定义完整，但缺少真实模型下独立端到端执行记录 |
| 除 DeepSeek 外的 Provider（openai/qwen/glm/anthropic/gemini 等）的真实可用性 | **NOT VERIFIED** | 仅白名单代码存在，无真实凭据与验证记录 |
| 完整真实模型 E2E happy-path（全链路成功收尾） | **NOT VERIFIED** | 曾因账户余额耗尽未跑完，非代码缺陷但无成功证据 |
| 真实 OCR 能力 | **PARTIAL** | 依赖缺失，未完成 |
| 印刷页码在无独立页码行文档上的识别 | **PARTIAL** | 仅启发式，不臆造 |
| 证据图的 HTTP 路由暴露 | **未暴露** | 证据图为服务层/SQLite 能力，当前 `/v1/*` 无证据图专用路由（论文 `claims` 路由走旧 `EvidenceLedger`）；调用方为服务层与测试 |

---

## 10. 相关文档

- 功能完成度与测试结果、遗留问题：见 `docs/delivery/RESEARCHFORGE_DEVELOPMENT_STATUS.md`。
- 架构审计与证据图架构：见 `docs/architecture/RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`、`docs/architecture/RC6_EVIDENCE_GRAPH_ARCHITECTURE.md`。
- 各 RC 阶段验收：见 `docs/acceptance/`。

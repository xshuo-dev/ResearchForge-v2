# ResearchForge 开发状态说明（交付文档 3/4）

> **文档定位**：本项目对外提交的**开发状态**说明，覆盖 RC1–RC6.3 阶段进度、已实现功能、测试结果、当前限制、遗留问题与下一阶段计划。
> **审计基线**：Git 分支 `fix/thesis-workspace-delivery-rc1`，HEAD `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 检查点）。
> **审计日期**：2026-11-26（Asia/Shanghai）。
> **审计性质**：只读审计。**历史报告中的数据均已与现有代码和测试证据交叉核验**；对无法核实之处如实标注，**不修改代码以迎合文档**。

---

## 0. 状态口径

本文档对功能状态仅使用以下五种，与验收报告口径一致：

| 状态 | 含义 |
|---|---|
| **PASS** | 实现且有测试或运行证据 |
| **PARTIAL** | 部分实现 |
| **BLOCKED** | 存在阻塞 |
| **PLANNED** | 尚未实施 |
| **NOT VERIFIED** | 缺少足够验证证据 |

> **重要提醒**：不同阶段/不同测试集合的结果**不可简单相加**后宣称为全项目测试总数。本文档在第 5 节明确区分各测试集合，不做合并汇总冒充总数。

---

## 1. RC1–RC6.3 阶段进度

### 1.1 阶段总览

| 阶段 | 主题 | 目标达成 | 遗留问题（详见各节） |
|---|---|---|---|
| RC1 | Conversation Workspace / 基础交互工作台 | 真实端到端验收 PASS | 发行包依赖缺陷；Agent 迭代预算上报 |
| RC2 | Provider Gateway / Harness 基础设施 | 模型接入链路 PASS | 历史 Ark 凭据仅保留未启用 |
| RC3 | 真实模型接入问题定位 | 模型无关设施 PASS | 真实模型推理项 BLOCKED（账户未激活） |
| RC4 | DeepSeek 官方 API 真实执行 | 真实执行 PASS | 多 Agent 并行当时 PARTIAL；费用统计 PARTIAL |
| RC5 | DAG 多 Agent 并行调度 | 主链路 PASS | 结果完整性/隔离/终止语义 PARTIAL |
| RC5.1 | 失败传播、产物完整性、上下文隔离、恢复可靠性 | P0/P1 缺陷修复 | 完整 happy-path 未跑完；13 项既有测试签名失败 |
| RC6 | Research Intelligence 架构 | 架构确立 | 多 Agent 工作流未整体开发 |
| RC6.1 | Evidence Graph | PASS | 版本号偏差（v12）；13 项既有失败 |
| RC6.2 | Literature Verification | PASS | 真实 API 间歇性；13 项既有失败 |
| RC6.3 | PDF Evidence Extraction | 主体 PASS | OCR/复杂版面/印刷页码 PARTIAL |

---

### 1.2 RC1：Conversation Workspace / 基础交互工作台

- **目标**：搭建对话式交互工作台，打通真实模型、真实工具、真实事件、真实持久化与论文工作台的端到端链路。
- **主要设计**：以 Sidecar 承载后端，会话先行，模型解析目标，论文工作台提供章节撰写、文献检索、DOCX 导出。
- **新增功能**：Conversation Workspace、论文大纲生成、章节初稿/润色、文献辅助、数据持久化、Word 导出。
- **核心代码文件**：`runtime/sidecar/server.py`、`runtime/thesis/service.py`、`runtime/thesis/writing.py`、`runtime/thesis/docx.py`、`runtime/thesis/literature.py`、`packages/workbench-ui/src/components/pages/ConversationWorkspace.tsx`。
- **测试结果**（据 `docs/acceptance/RC1_REAL_E2E_ACCEPTANCE_REPORT.md`、`RC1_REAL_E2E_EVIDENCE.md`）：
  - DeepSeek 真实 API **PASS**（真实 HTTP 200，模型 `deepseek-flash`，记录 token 用量）。
  - Agent 真实执行 **PASS**（真实任务、模型、工具、事件、输出文件）。
  - F1 大纲 / F2 章节初稿 / F3 润色 / F4 Crossref 文献 / F5 持久化 / F6 DOCX 导出 **PASS**。
- **遗留问题**：
  1. **发行包依赖缺陷**：正式发行包 Python 环境漏打包 `fastmcp-slim[client]` 的传递依赖（`py-key-value-aio`、`exceptiongroup`），导致 Agent 运行时无法启动。**属打包缺陷**，须在正式分发前修复并重新打包。
  2. Agent 迭代预算：达 `maxIterations` 时记录 `MaxIterationsReached`，属预算控制行为（后由 RC5.1 修正其完成语义）。

---

### 1.3 RC2：Provider Gateway / Harness 基础设施

- **目标**：实现安全的模型接入网关与 Harness 基础设施闭环。
- **主要设计**：Sidecar 提供 `/v1/provider` 路由，密钥以 **Windows DPAPI** 加密存储，仅返回脱敏状态。
- **新增功能**：Provider 配置路由、DPAPI 密钥存储、脱敏状态查询、连接测试、Provider 类型契约与前端模型中心表单。
- **核心代码文件**：`runtime/sidecar/server.py`、`runtime/sidecar/store.py`、`runtime/llm_provider.py`、`runtime/security/secrets.py`、`packages/contracts/ts/types.ts`、`packages/workbench-ui/src/components/pages/Models.tsx`、`apps/desktop/src-tauri/src/lib.rs`。
- **测试结果**（据 `docs/acceptance/RC2_REAL_MODEL_HARNESS_ACCEPTANCE_REPORT.md`）：
  - Provider 配置保存、DPAPI 存储、脱敏状态、连接测试 **PASS**。
  - 支持 Provider 白名单代码验证通过。
- **遗留问题**：历史 Ark（火山引擎）DPAPI 凭据被保留但**未启用**，默认路由不使用 Ark。

---

### 1.4 RC3：真实模型接入问题定位

- **目标**：定位真实模型接入问题，验证模型无关的 Harness 基础设施。
- **主要设计**：排查历史 Ark 凭据与模型激活状态，真实请求 24 个文本模型，如实区分「账户未激活」与「基础设施问题」。
- **新增功能**：无新增业务功能，属诊断与定位阶段。
- **核心代码文件**：沿用 RC2 的 Provider 链路；诊断证据见 `docs/audit/`（`MAGPIE_*`、`CLOUDBASE_MODEL_CONNECTIVITY.md`、`DEEPSEEK_API_CALL_TRACE.md`）。
- **测试结果**（据 `docs/acceptance/RC3_REAL_MODEL_HARNESS_E2E_ACCEPTANCE_REPORT.md`）：
  - **模型无关**的 Harness 基础设施 **PASS**。
  - **依赖真实模型推理**的验收项 **BLOCKED**（账户 `2131727428` 未在 Ark 控制台激活任何模型，24 个模型 0 成功，错误为 `ModelNotOpen`/`NotFound`）。**未伪造任何模型响应。**
- **遗留问题**：账户无可用激活模型；Ark 非 DeepSeek 官方，须切换至 DeepSeek 官方 API（由 RC4 承接）。

---

### 1.5 RC4：DeepSeek 官方 API 真实执行

- **目标**：切换并验证 DeepSeek 官方 API 的真实端到端执行。
- **主要设计**：默认路由指向 `https://api.deepseek.com`，模型 `deepseek-flash`，密钥 `DEEPSEEK_API_KEY`（DPAPI 安全存储），不回退 Ark。
- **新增功能**：真实 DeepSeek 连通性验证、Orchestrator 自动任务规划、专业 Agent 真实执行、流式响应、SSE 事件实时更新、Session 恢复。
- **核心代码文件**：`runtime/llm_provider.py`、`runtime/harness/orchestrator.py`、`runtime/harness/agent_runner.py`、`runtime/adapters/openhands/adapter.py`。
- **测试结果**（据 `docs/acceptance/RC4_DEEPSEEK_PROVIDER_REPORT.md`）：
  - Provider 配置、DPAPI、真实模型请求、流式、Orchestrator 规划、Literature/Methodology/Writing Agent 真实执行、真实工具调用、文件生成、SSE、Session 恢复、模型路由（不回退 Ark）**PASS**。
  - **多 Agent 协作（并行）** **PARTIAL**（当时为三个 Agent 顺序执行 + 共享上下文，**非并行**）。
  - **Token/费用统计** **PARTIAL**（`token.usage` 已记录；费用因无价格映射为 unknown，未伪造为 0）。
- **遗留问题**：并行尚未实现（RC5 承接）；费用价格映射缺失。

---

### 1.6 RC5：DAG 多 Agent 并行调度

- **目标**：实现 DAG 多 Agent 并行编排，验证依赖门控、并行执行、上下文隔离与恢复。
- **主要设计**：`DagScheduler` 将计划组织为 DAG，依赖均满足的节点并发派发；每节点独立任务/运行/事件与私有工作目录。
- **新增功能**：DAG 调度器、Research Director、依赖门控、并行派发、DAG 持久化、重启恢复、孤儿运行对账。
- **核心代码文件**：`runtime/harness/dag_scheduler.py`、`runtime/harness/workspace_policy.py`、`runtime/harness/agent_registry.py`、`runtime/harness/pricing.py`、`runtime/sidecar/store.py`（v8–v10 迁移）。
- **测试结果**（据 `docs/acceptance/RC5_DAG_MULTI_AGENT_REPORT.md`）：
  - DAG 调度器、并行执行、Research Director、事件流、Token 统计、真实模型调用、真实工具、DAG 持久化与恢复、孤儿对账 **PASS**。
  - **Context Isolation** **PARTIAL**、**Result Aggregation** **PARTIAL**、**文件产物落盘** **PARTIAL**、**max-iterations 完成语义** **PARTIAL**（已知缺陷）。
  - **真实并行证据**：lit/method/data 三节点**同秒并发派发**；write 节点在依赖完成时刻才派发，**依赖门控生效**。
- **遗留问题**：失败被当完成、产物被冒用、隔离不严、重启误复活等 P0/P1 可靠性缺陷（由 RC5.1 修复）。

---

### 1.7 RC5.1：失败传播、产物完整性、上下文隔离与恢复可靠性

- **目标**：修复 RC5 的 P0/P1 可靠性缺陷，建立终态不可变语义。
- **主要设计**：
  - **P0 失败传播**：`MaxIterationsReached` 等运行上限错误经 `AgentTurnFailed` 正确传播；重试置回 `READY`；依赖失败门控；`dag.failed` 事件；存储层终态不可变。
  - **P1 产物完整性**：`_detect_output_file` 严格按声明文件名验证，无「最大文件」回退，不接受他 Agent/项目根文件。
  - **上下文隔离**：每 Agent 节点独立私有工作目录，越界写失败，并发同名产物互不覆盖。
  - **恢复可靠性**：Sidecar 重启仅中断非终态节点，终态不复活。
- **新增功能**：失败类型/分类/traceback 持久化、产物哈希、工作区隔离、恢复对账、成本防护 Schema v11。
- **核心代码文件**：`runtime/adapters/openhands/adapter.py`、`runtime/harness/dag_scheduler.py`、`runtime/harness/workspace_policy.py`、`runtime/sidecar/store.py`（v11）、`runtime/costguard/`、`runtime/supervisor/state.py`。
- **测试结果**（据 `docs/acceptance/RC5.1_HARNESS_RELIABILITY_REPORT.md`、`RC5.1_FINAL_AUDIT_REPORT.md`）：
  - Failure Propagation、Output Integrity、Context Isolation、DAG Recovery **PASS**。
  - End-to-End Research Workflow **PARTIAL**（代码与失败语义经真实 DeepSeek 验证；完整 happy-path 因账户余额耗尽未跑完，**诚实 skip，未伪造成功**）。
  - **离线全量回归**：`243 passed, 4 skipped`（RC5.1 报告口径）。
  - **RC5.1 E2E（真实 DeepSeek）**：`1 passed, 1 skipped`（`test_a_failing_node_is_never_marked_success` PASS；`test_parallel_research_dag_produces_isolated_verified_deliverables` 因余额耗尽 SKIP）。
- **遗留问题**：
  1. **13 项既有测试签名失败**（详见第 6 节，**不可隐去**）。
  2. 完整真实模型 happy-path 未跑完（余额约束）。

---

### 1.8 RC6：Research Intelligence 架构

- **目标**：确立「研究智能」架构方向，将证据溯源作为核心差异化能力。
- **主要设计**：以 Evidence Graph 为底座，向上承接文献真实性核验与 PDF 证据提取；规划 Claim Verification、Multi-Agent Review、Research Quality Evaluation。
- **新增功能**：本阶段为架构确立，具体能力由 RC6.1–RC6.3 逐项落地。
- **核心代码文件**：架构文档 `docs/architecture/RC6_EVIDENCE_GRAPH_ARCHITECTURE.md`、`docs/architecture/RC6.3_PDF_EXTRACTION_DESIGN.md`。
- **测试结果**：本阶段无独立测试集合；能力验收见 RC6.1–RC6.3。
- **遗留问题**：**RC6 完整多 Agent 工作流未整体开发**（RC6.1–RC6.3 各阶段明确声明未开发多 Agent 工作流）。

---

### 1.9 RC6.1：Evidence Graph

- **目标**：把旧的扁平 `EvidenceLedger`（JSON 塞 body）升级为真实、可持久化的图结构。
- **主要设计**：六类实体 + 显式有向边；每节点稳定 `*_id` + 创建时间/来源；置信度与验证状态分列；验证绝不自我声明。
- **新增功能**：`EvidenceGraphService`、验证规则、旧数据回填、v12 迁移、迁移原子性修复（显式 `BEGIN`）。
- **核心代码文件**：`runtime/thesis/evidence_graph.py`、`runtime/sidecar/store.py`（v12）、`runtime/thesis/__init__.py`、`tests/unit/test_evidence_graph.py`、`tests/integration/test_evidence_graph_integration.py`。
- **测试结果**（据 `docs/acceptance/RC6.1_EVIDENCE_GRAPH_REPORT.md`）：
  - 专项：`42 passed`（单元 19 + 集成 23）。
  - 回归：`31 passed`（store/thesis_core/conversation_store）；`67 passed`（含证据图）。
  - 真实库行证据：实体、边、验证记录落库，Claim 可端到端追溯到 DOI + 页码。
- **遗留问题**：
  1. **版本号偏差**：证据图为 **v12**（非任务书字面 v11），因 v11 已被 RC5.1 成本防护占用，属**保护性调整**，已声明。
  2. RC5.1 的 13 项测试失败（范围外，未修复）。

---

### 1.10 RC6.2：Literature Verification

- **目标**：对文献做真实元数据核验，建立六状态验证与证据图集成。
- **主要设计**：Crossref 优先、OpenAlex 第二来源；六状态不可折叠；网络失败 ≠ 文献不存在；不凭模型标 VERIFIED。
- **新增功能**：`LiteratureVerifier`、六状态、字段比对、`record_verification`（证据图集成）、DOI 核验只升级。
- **核心代码文件**：`runtime/thesis/literature_verify.py`、`runtime/thesis/literature.py`、`runtime/thesis/evidence_graph.py`、`pytest.ini`（`realnetwork` 标记）、`tests/unit/test_literature_verify.py`、`tests/integration/test_literature_verification_integration.py`。
- **测试结果**（据 `docs/acceptance/RC6.2_LITERATURE_VERIFICATION_REPORT.md`）：
  - 专项：`29 passed`（单元 16 + 集成 13，含 3 项真实 API）。
  - 真实 API 证据：真实 DOI 判 `PARTIALLY_VERIFIED`（作者不匹配，**诚实结论**）；错误标题 `PARTIALLY_VERIFIED`；错误 DOI `NOT_FOUND`。
  - 回归：`108 passed`。
- **遗留问题**：
  1. 真实 API 测试的**间歇性**（网络波动时按设计跳过并标记 BLOCKED，非伪报）。
  2. RC5.1 的 13 项测试失败（范围外，未修复）。
  3. 无需新迁移（核验结果写入既有 `evidence_verifications`）。

---

### 1.11 RC6.3：PDF Evidence Extraction

- **目标**：真实 PDF 解析 → 原文证据提取 → 原文定位 → 证据图集成。
- **主要设计**：复用 `parse_pdf`；`quote_present` 锚定原文，拒绝伪造；物理页与印刷页严格区分；v13 扩展 JSON 列。
- **新增功能**：`PDFEvidenceExtractor`、按页解析、原文片段提取、文档/文本双哈希、Locator 页码关联、证据图持久化、v13 迁移。
- **核心代码文件**：`runtime/thesis/pdf_extractor.py`、`runtime/thesis/pdf.py`、`runtime/thesis/evidence_graph.py`、`runtime/sidecar/store.py`（v13）、`tests/unit/test_pdf_extractor.py`、`tests/integration/test_pdf_evidence_extraction.py`。
- **测试结果**（据 `docs/acceptance/RC6.3_EVIDENCE_EXTRACTION_REPORT.md`）：
  - 专项：`24 passed`（单元 14 + 集成 10）。
  - 真实 PDF 样本：多页可搜索 / 扫描件 / 空白 / 损坏 / 非 PDF / v2 版本 6 类，均以真实 `reportlab` 字节流构造。
  - 真实库证据：`SCHEMA_VERSION=13`、`integrity=ok`、`text_hash==quote_sha256`、`exact_text` 逐字命中物理页、Claim→Evidence→Source→Locator 链路完整。
  - 回归：`96 passed`（含 RC6.2 两条 realnetwork 因瞬时网络抖动单独重跑通过）。
- **遗留问题**：
  1. **真实 OCR PARTIAL**（依赖缺失，未完成）。
  2. **复杂版面 PARTIAL**（表格/图注启发式，不冒充精确）。
  3. **印刷页码 PARTIAL**（仅识别独立页码行，否则不可用）。

---

## 2. 已实现功能矩阵

> 「证据」列指向可追溯的代码、测试或验收报告。**状态仅使用 PASS / PARTIAL / BLOCKED / PLANNED / NOT VERIFIED。**

| 模块 | 功能 | 状态 | 证据 |
|---|---|---|---|
| 会话 | 创建会话 / 会话消息持久化 | **PASS** | `conversation.py`、v6 迁移、`tests/unit/test_conversation_store.py`、`test_conversation_service.py` |
| 规划 | Harness Orchestrator 目标解析（真实模型） | **PASS** | `orchestrator.py`、RC4 验收（9 任务 + dependsOn） |
| 规划 | 两步确认（预览计划 → 确认创建） | **PASS** | `conversation.py::confirm_plan`、RC1 验收 |
| DAG | DAG 节点/依赖/状态持久化 | **PASS** | `dag_scheduler.py`、v7 迁移、RC5 验收 |
| DAG | 依赖门控（上游未完成则等待） | **PASS** | `dag_scheduler.py` 调度循环、RC5（write 节点延迟派发） |
| DAG | 多 Agent 真实并行执行 | **PASS** | `dag_scheduler.py`、RC5（同秒并发） |
| DAG | 失败传播（依赖失败/重试耗尽） | **PASS** | `_record_failure`/`DependencyFailed`、RC5.1 |
| DAG | 产物完整性（严格文件名验证） | **PASS** | `_detect_output_file`、RC5.1 |
| DAG | 上下文隔离（私有工作目录） | **PASS** | `workspace_policy.py`、RC5.1 |
| DAG | 恢复可靠性（终态不复活） | **PASS** | `store.recover_dags/recover_interrupted`、RC5.1 |
| 执行 | Agent 循环（OpenHands SDK） | **PASS** | `adapters/openhands/adapter.py`、RC1/RC4 |
| 执行 | 工具调用（终端/文件/任务） | **PASS** | `executor.py`、`policy.py`、RC1 事件流 |
| 执行 | 命令白名单 + 通用 shell 禁止 | **PASS** | `policy.py::DEFAULT_ALLOWED_PROGRAMS`/`FORBIDDEN_PROGRAMS` |
| 执行 | 审批门（非白名单转审批请求） | **PASS** | `policy.py`、`approvals` 表 |
| 执行 | 进程树终止与存活核验 | **PASS** | `executor.py::kill_tree/pid_alive` |
| 事件 | 统一事件契约 `rf.task.event.v1` | **PASS** | `store.py::SCHEMA`、`events.py::map_event` |
| 事件 | SSE 实时事件流（断点续接） | **PASS** | `server.py::_stream`、RC4（82 事件） |
| Provider | DeepSeek 官方 API 接入 | **PASS** | `llm_provider.py`、RC4 |
| Provider | DPAPI 密钥存储 + 脱敏状态 | **PASS** | `secrets.py`、`server.py::_provider`、RC2/RC4 |
| Provider | 连接测试（真实 litellm 调用） | **PASS** | `server.py::_provider` test、RC4 |
| Provider | 多 Provider 白名单（非 DeepSeek） | **NOT VERIFIED** | 白名单代码存在，无真实凭据验证 |
| 成本 | 逐请求审计 `llm_call_log` | **PASS** | `costguard/audit.py`、v11、RC5.1 |
| 成本 | 预算预留/结算/日预算 | **PASS** | `costguard/budget.py`、v11 |
| 成本 | 模型价格映射 | **PARTIAL** | 无价格时记 unknown，不伪造为 0（RC4） |
| Agent | 10 个专业 Agent 注册定义 | **PASS** | `agent_registry.py`、`/v1/agents` |
| Agent | Research Planner / Literature / Methodology / Writing / Data 真实执行 | **PASS** | RC4/RC5 真实产物 |
| Agent | Research Gap / Outline / Citation / Reviewer / Formatting 独立端到端 | **NOT VERIFIED** | 注册定义完整，缺真实端到端记录 |
| 论文 | 章节撰写（草稿/润色/扩写 + 保存门控） | **PASS** | `thesis/writing.py`、`service.py`、RC1 F2/F3 |
| 论文 | 文献检索（Crossref） | **PASS** | `thesis/literature.py`、RC1 F4 |
| 论文 | 文献记录导入导出（BibTeX） | **PASS** | `thesis/bibliography.py`、`service.py` |
| 论文 | 引用完整性检查 | **PASS** | `thesis/review.py`、`test_thesis_core.py` |
| 论文 | DOCX 导出 | **PASS** | `thesis/docx.py`、RC1 F6 |
| 证据 | Evidence Graph 六实体 + 边 | **PASS** | `evidence_graph.py`、v12、RC6.1 |
| 证据 | 验证规则（拒绝自声明 verified） | **PASS** | `verify_evidence`、RC6.1 |
| 证据 | 旧数据回填（不静默丢弃） | **PASS** | `backfill_legacy_evidence`、RC6.1 |
| 证据 | 文献六状态核验 | **PASS** | `literature_verify.py`、RC6.2 |
| 证据 | Crossref/OpenAlex DOI 查询与交叉验证 | **PASS** | `literature.py::fetch_by_doi`、RC6.2 |
| 证据 | 验证历史 append-only | **PASS** | `evidence_verifications`、RC6.2 |
| 证据 | PDF 导入与按页解析 | **PASS** | `pdf_extractor.py`、`pdf.py`、RC6.3 |
| 证据 | 原文片段锚定（拒绝离页文本） | **PASS** | `quote_present`、RC6.3 |
| 证据 | 文档/文本双 SHA256 | **PASS** | `document_sha256`、`quote_sha256`、RC6.3 |
| 证据 | Locator 页码关联 | **PASS** | v13 Locator、RC6.3 |
| 证据 | 真实 OCR | **PARTIAL** | OCR 依赖缺失，未完成（RC6.3） |
| 证据 | 复杂 PDF 版面（表格/图注） | **PARTIAL** | 启发式，不冒充精确（RC6.3） |
| 证据 | 印刷页码识别 | **PARTIAL** | 仅独立页码行可靠（RC6.3） |
| 研究流程 | LangGraph 阶段流程 + 人工中断恢复 | **PASS** | `research/workflow.py`、`research/runner.py` |
| 证据 | 论点与证据语义验证（Claim Verification） | **PLANNED** | RC6.4，未实施 |
| 证据 | 多 Agent 自动审稿 | **PLANNED** | RC6.5，未实施 |
| 证据 | 研究质量评价 | **PLANNED** | RC6.6，未实施 |
| 全链路 | 完整真实模型 E2E happy-path | **PARTIAL** | RC5.1 余额耗尽未跑完 |

---

## 3. 测试与质量情况

### 3.1 测试分层

| 类别 | 内容 | 位置 |
|---|---|---|
| 单元测试 | Store、证据图、文献核验、PDF 提取、策略、Provider、Conversation、Thesis 等 | `tests/unit/` |
| 集成测试 | 会话路由、证据图、文献核验、PDF 提取、DAG 可靠性、研究 E2E、Sidecar Harness 等 | `tests/integration/` |
| 端到端测试 | RC5 DAG 可靠性 E2E（真实模型）、研究流程 E2E | `tests/integration/test_rc5_dag_reliability_e2e.py`、`test_research_e2e.py` |
| 真实模型 API 测试 | 需 `DEEPSEEK_API_KEY`，缺失时跳过 | `test_agent_run.py`、`test_agent_profile.py` |
| 真实文献 API 测试 | `@pytest.mark.realnetwork`，不可达时按 BLOCKED 跳过 | `test_literature_verification_integration.py` |
| 真实 PDF 解析测试 | `reportlab` 现场生成真实 PDF | `test_pdf_extractor.py`、`test_pdf_evidence_extraction.py` |
| 数据库迁移测试 | 迁移成功/回滚/幂等/版本推进 | `test_evidence_graph_integration.py` 等 |
| 历史回归测试 | RC1–RC6.3 既有相关测试 | 各阶段回归命令 |

### 3.2 离线测试 vs 真实外部 API 测试

**离线测试（不依赖外网与真实模型）**：

- 本次审计实际重跑（排除 RC5.1 可靠性文件后）：

```
.venv/Scripts/python.exe -m pytest tests/unit tests/contracts tests/integration tests/runtime-integration \
  --ignore=tests/integration/test_rc5_dag_reliability_e2e.py --ignore=tests/unit/test_rc5_harness_reliability.py -q
320 passed, 4 skipped in 89.31s
```

- **4 项跳过原因**（`-rs` 实测）：
  - `test_skill_parser.py:135`：symlinks 不适用于当前账户。
  - `test_agent_profile.py:207`、`test_agent_run.py:95`、`test_agent_run.py:154`：需要 `DEEPSEEK_API_KEY`（未导出）。

**真实外部 API 测试**：

- 文献核验 `realnetwork`：本次网络可达时**真实执行**（RC6.2 记录 3 项通过）；网络波动时按设计**跳过并标记 BLOCKED**。
- 真实模型：RC1/RC4/RC5/RC5.1 曾以真实 DeepSeek 调用执行；**账户余额耗尽时相关 E2E 诚实跳过**。
- **真实 PDF 解析**：使用真实 `reportlab` 字节流样本，非静态 JSON 冒充。

> **口径强调**：上述 `320 passed` 是**本次审计重跑的特定集合**结果，与 RC5.1 报告的 `243 passed`、RC6.x 各阶段专项结果**属于不同测试集合**，**不可相加**为「全项目测试总数」。

### 3.3 RC5.1 既有 13 项测试签名问题（必须披露，不可隐去）

- **现象**：`tests/unit/test_rc5_harness_reliability.py` **13 项失败**，本次审计已**实际复现**：

```
13 failed, 5 passed in 30.81s
```

- **根因**：未提交的 RC5.1 测试中 `FakeAgentRunner.start()` 签名**缺少 `dag_id` 参数**，与 `runtime/harness/dag_scheduler.py` 的实际调用不匹配（调度器以关键字参数传入 `dag_id`、`agent_name`）。失败表现为 `TypeError` 被捕获后断言不匹配（如 `assert 'TypeError' == 'MaxIterationsReached'`）。
- **归属声明**：该失败在移除 RC6.1–RC6.3 全部改动后**仍然存在**，**与 RC6.1–RC6.3 无关**。属**既有未提交工作的内部不一致**，RC6.1–RC6.3 各阶段均声明**未修复**（避免越界改动 RC5.1 测试），本次审计同样**未修复**。
- **处理原则**：**不隐去、不归咎于后续阶段**，在此如实记录，待后续在 RC5.1 范围内修复。

### 3.4 质量观察

- **无伪造**：所有真实外部依赖不可达时显式标记失败/跳过，不以模拟数据冒充真实结果。
- **价格诚实**：无价格映射时成本记 unknown，不伪造为 0。
- **迁移可靠**：每版本显式事务，失败整版本回滚，重复迁移幂等。
- **证据不自我声明**：验证状态由真实证明或已存验证记录推导。

---

## 4. 当前限制与风险

以下为**真实存在的限制与风险**，不做弱化：

| # | 限制/风险 | 状态 | 说明 |
|---|---|---|---|
| 1 | **OCR 能力不足** | **PARTIAL** | 当前环境缺少 `pytesseract`/`pdf2image`/`pdfplumber`/`fitz`；扫描件**检测**已实现，但**真实 OCR 未完成**；扫描件被明确标记，不假定已提取文字 |
| 2 | **复杂 PDF 版面解析限制** | **PARTIAL** | 表格识别沿用 `pdf.py` 启发式（输出 confidence，不冒充精确）；图注识别能力有限 |
| 3 | **印刷页码识别限制** | **PARTIAL** | 仅在页面出现独立页码行时可靠识别，否则标记不可用，**不臆造** |
| 4 | **完整真实模型 E2E 验收限制** | **PARTIAL** | RC5.1 完整 happy-path 曾因账户余额耗尽未跑完；受余额/配额/网络约束，非代码缺陷但无成功证据 |
| 5 | **RC5.1 遗留测试问题** | **存在** | 13 项既有测试签名失败（`FakeAgentRunner.start()` 缺 `dag_id`），与 RC6.1–RC6.3 无关，未修复 |
| 6 | **论点与证据语义验证未完成** | **PLANNED** | Claim Verification（RC6.4）尚未实施；当前证据系统解决「可追溯与真实性」，尚未解决「论点与证据的语义匹配」 |
| 7 | **多 Agent 自动审稿未完成** | **PLANNED** | Multi-Agent Review（RC6.5）尚未实施 |
| 8 | **研究质量评价未完成** | **PLANNED** | Research Quality Evaluation（RC6.6）尚未实施 |
| 9 | **发行包依赖缺陷** | **存在** | 发行包漏打包传递依赖（`py-key-value-aio`、`exceptiongroup`），正式分发前须修复并重新打包 |
| 10 | **真实外部依赖间歇性** | **存在** | 文献核验依赖 Crossref/OpenAlex 可达性，模型执行依赖 DeepSeek 余额；受限时相关测试跳过并标记 BLOCKED |
| 11 | **多 Provider 未验证** | **NOT VERIFIED** | 除 DeepSeek 外的 Provider 仅白名单代码，无真实验证 |

---

## 5. 遗留问题汇总

| # | 遗留问题 | 归属阶段 | 是否已修复 | 影响 |
|---|---|---|---|---|
| 1 | 13 项测试签名失败（`FakeAgentRunner.start()` 缺 `dag_id`） | RC5.1 | **否** | RC5.1 可靠性测试覆盖不完整 |
| 2 | 发行包传递依赖缺失 | RC1 | **否**（须纳入发行构建） | 正式发行包 Agent 不可用 |
| 3 | 完整真实模型 E2E happy-path 未跑完 | RC5.1 | **否**（受余额约束） | 全链路成功收尾无证据 |
| 4 | 真实 OCR 未完成 | RC6.3 | **否** | 扫描件无法提取文字 |
| 5 | 复杂版面/印刷页码启发式 | RC6.3 | **否** | 精确性受限 |
| 6 | 模型价格映射缺失 | RC4 | **否** | 成本统计为 unknown |
| 7 | 证据图版本号偏差（v12 非 v11） | RC6.1 | **已声明**（保护性调整） | 与任务书字面值不同，功能一致 |
| 8 | 多 Provider 未真实验证 | RC2 起 | **否** | 仅 DeepSeek 为生产可用 |

---

## 6. 下一阶段计划

以下均为**计划**，**未实施**，不写成已交付功能：

### RC6.4：Claim Verification（论点验证）

- **目标**：对论点与其证据做语义级验证，检查论点是否被证据真实支撑。
- **规划内容**（据 `docs/architecture/RC6_EVIDENCE_GRAPH_ARCHITECTURE.md`）：引用完整性 + 方法一致性 + 事实冲突检测；新增 `citation-checker`、`method-reviewer`、`fact-conflict-detector` 等能力；依托 `verifier.py` 与 RC6.3。
- **预期验收**：文内↔文末一致；遗漏/孤立被标记；冲突显式记录。
- **状态**：**PLANNED**

### RC6.5：Multi-Agent Review（多 Agent 审稿）

- **目标**：多视角并行审稿并合并意见。
- **规划内容**：接入 DAG 的多审稿 Agent；意见带来源；无隔离冲突。
- **预期验收**：审稿并行真实执行；意见可追溯。
- **状态**：**PLANNED**

### RC6.6：Research Quality Evaluation（研究质量评价）

- **目标**：多维质量评分与门槛校验。
- **规划内容**：质量评分与评价维度、阈值；由 Research Director 整合；未达标不静默通过。
- **预期验收**：质量分可计算、可追溯；未达标被拦截。
- **状态**：**PLANNED**

> **顺序关系**：RC6.4 → RC6.5 → RC6.6。RC6.3 验收报告已明确「完成本阶段，停止，不自动进入 RC6.4」。

---

## 7. 相关文档

- 架构与设计：见 `docs/delivery/RESEARCHFORGE_TECHNICAL_DESIGN.md`。
- 项目概览与完成度：见 `docs/delivery/RESEARCHFORGE_PROJECT_OVERVIEW.md`。
- 各 RC 阶段验收报告：见 `docs/acceptance/`。
- 风险清单：见 `docs/audit/FINAL_RISK_LIST.md`。

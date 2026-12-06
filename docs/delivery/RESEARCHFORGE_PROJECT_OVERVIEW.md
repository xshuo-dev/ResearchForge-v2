# ResearchForge 项目概览（交付文档 1/4）

> 文档定位：本项目对外提交的**项目技术说明文档**之一，面向项目验收人员、技术评审人员、潜在合作开发人员与后续接手工程师。
> 文档性质：基于对仓库**实际代码、实际配置、实际测试结果与既有验收报告**的只读审计编制。**不包含任何宣传性表述，不夸大项目能力。**
> 审计基线：Git 分支 `fix/thesis-workspace-delivery-rc1`，HEAD `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 检查点）。
> 审计日期：2026-11-26（Asia/Shanghai）。
> 审计方式：只读审计。未修改任何业务代码、数据库 Schema 与既有文档；未执行迁移；未格式化代码；未创建 commit。本套文档为本次唯一新增产物。

---

## 1. 项目简介

**ResearchForge** 是一个面向**科研与学术论文工作流**的 **AI Agent Harness（智能体承载）平台**。它以本地 Sidecar 进程为后端载体，把「自然语言研究目标 → 任务规划 → 多专业 Agent 并行执行 → 工具调用 → 证据溯源 → 论文生成与质量校验」的完整链路，组织成一条可持久化、可观测、可中断恢复的工作流。

项目最初是论文管理后台，随后按增量重构路线升级为 **Enterprise AI Research Harness**：吸收通用 Agent Harness 的执行能力（任务规划、工具调用、审批门、事件流、产物追踪），核心差异化在于**面向学术研究的专业 Agent 体系**与**可追溯的学术证据系统**。

**需要明确的边界**：本项目是**内部测试候选**阶段的工程产物，尚未对外正式发布。部分能力（尤其是真实模型端到端全链路、OCR、复杂 PDF 版面）仍存在已记录、已声明的局限。本文档对这些局限不做弱化处理。

---

## 2. 项目定位

| 维度 | 说明 |
|---|---|
| 产品类型 | 本地优先（local-first）的 AI Agent Harness 平台，含桌面端、Web 静态回放构建与本地后端 |
| 面向用户 | 需要完成科研选题、文献梳理、方法设计、论文撰写与质量校验的研究人员 / 学生 / 工程团队 |
| 核心价值 | 把「模型推理」与「可验证的学术证据」绑定：模型产出必须落到真实文件、真实文献、真实原文片段，并可逐层追溯 |
| 与通用 Agent 平台的区别 | 专业科研 Agent 注册表、DAG 多 Agent 并行调度、证据图（Evidence Graph）、文献真实性核验、PDF 原文证据提取 |
| 交付形态 | 桌面应用（Tauri 2）+ 本地 Sidecar 后端 + SQLite 持久化；另有 Web 端静态构建用于回放/展示 |

---

## 3. 核心目标

通过**统一的 Agent Runtime、多模型调用、专业科研 Agent、工具执行与证据溯源**，实现从科研任务规划到论文生成与质量验证的完整工作流。具体包含五个目标：

1. **统一执行内核**：所有 Agent 与研究流程经同一套 Harness Runtime 执行，任务、运行、事件、产物统一落库，事件以统一契约 `rf.task.event.v1` 对外流式返回。
2. **多模型接入**：通过 Provider 网关以统一协议接入大模型，密钥受操作系统级安全存储保护，不在日志/事件/接口中回显明文。
3. **专业科研 Agent**：以注册表形式定义一组分工明确的科研 Agent，由 DAG 调度器按依赖关系组织，支持并行执行与失败传播。
4. **工具与文件执行**：Agent 通过受策略约束的本地执行器调用文件与终端工具，所有写入限定在项目工作区内，越界写入被判定为违规。
5. **证据溯源**：建立可持久化的证据图，将论点（Claim）逐层追溯到证据（Evidence）、原始文献（Source）、定位器（Locator）与验证记录（Verification），并对接真实文献注册机构做真实性核验。

---

## 4. 功能概览

以下为当前仓库中**已实现并可运行**的能力概览。**完成度仅针对这些能力本身，不代表端到端全链路已完全验收**（详见第 6 节与《开发状态》文档）。

### 4.1 会话与任务规划

- **对话式工作台（Conversation Workspace）**：创建会话、发送自然语言研究目标、预览模型生成的项目计划、确认后创建真实项目与任务。
- **Harness Orchestrator**：调用真实模型把自然语言目标解析为结构化计划（项目名、研究方向、学科、学位层次、任务列表，含任务依赖与预期产物文件名）。
- **两步确认机制**：先展示计划、用户确认后再落库创建项目，避免未经确认即产生副作用。

### 4.2 Harness 执行内核

- **DAG 多 Agent 调度**：把计划组织为有向无环图，按依赖门控并行/串行派发，节点状态持久化。
- **Agent 执行与工具调用**：经 OpenHands SDK 驱动 Agent 循环，真实调用终端、文件编辑、任务追踪等工具。
- **事件流（SSE）**：执行事件以 Server-Sent Events 实时推送，客户端可按 `since` 序号断点续接。
- **终止语义与失败传播**：任务/DAG 终态不可被改写，失败按依赖传播至下游节点。
- **隔离与恢复**：每个 Agent 节点使用独立私有工作目录；Sidecar 重启仅中断非终态节点，不复活终态结果。

### 4.3 专业科研 Agent

- 已注册 **10 个专业 Agent**：Research Planner、Literature Agent、Research Gap Agent、Methodology Agent、Outline Agent、Writing Agent、Citation Agent、Reviewer Agent、Data Agent、Formatting Agent。
- 每个 Agent 具备角色、系统指令、支持任务、允许工具、模型偏好、输入/输出 schema、执行策略、超时与重试策略。
- **注意**：注册表中存在定义，不等于该 Agent 已具备完整、经真实测试的端到端能力（核验情况见《技术设计》文档的 Agent 状态表）。

### 4.4 论文工作台（Thesis Workspace）

- 论文项目/章节/文档管理、章节撰写（草稿/润色/扩写等模式，带保存门控）。
- 文献检索（默认 Crossref）、文献记录导入导出（BibTeX 等）、引用完整性检查。
- DOCX 导出（基于 `python-docx`，含模板与 Markdown/HTML 兜底）。

### 4.5 学术证据系统（RC6 差异化能力）

- **Evidence Graph（证据图）**：六类实体（Claim / Evidence / Source / Citation / Locator / Verification）与显式有向边，持久化于 SQLite。
- **Literature Verification（文献真实性核验）**：对接 Crossref / OpenAlex，六种验证状态，网络失败与「文献不存在」严格区分。
- **PDF Evidence Extraction（PDF 证据提取）**：按页解析、原文片段锚定、文档与文本双哈希、Locator 页码关联、证据图持久化。

### 4.6 基础设施

- **成本防护**：模型请求前置预算估计与配额校验，逐请求审计落库。
- **安全策略**：命令白名单、路径越界防护、密钥 DPAPI 加密与脱敏。
- **扩展体系**：技能（Skills）、插件（Plugins）、MCP 传输。
- **研究流程编排**：基于 LangGraph 的阶段化研究流程（plan→retrieve→experiment→verify→review→write），支持人工中断与恢复。

---

## 5. 开发阶段

项目按 **RC（Release Candidate）** 路线增量推进，每阶段有明确的基线（RC1 提交点）、目标、代码与验收报告。当前已推进至 **RC6.3**，**RC6.4–RC6.6 仍处于规划状态**。

| 阶段 | 主题 | 阶段结论（据验收报告与代码核验） |
|---|---|---|
| RC1 | Conversation Workspace / 基础交互工作台 | 真实端到端验收 PASS（含真实模型、文献、持久化、DOCX） |
| RC2 | Provider Gateway / Harness 基础设施 | 真实模型接入链路 PASS；密钥 DPAPI 存储、脱敏状态验证通过 |
| RC3 | 真实模型接入问题定位 | 模型无关 Harness 基础设施 PASS；依赖真实模型推理项因账户未激活模型而 BLOCKED |
| RC4 | DeepSeek 官方 API 真实执行 | 真实 DeepSeek 端点执行 PASS；多 Agent 并行当时为 PARTIAL |
| RC5 | DAG 多 Agent 并行调度 | 主链路 PASS；结果完整性 / 并发隔离 / 终止语义为 PARTIAL |
| RC5.1 | 失败传播、产物完整性、上下文隔离、恢复可靠性 | P0/P1 可靠性缺陷修复，报告/代码/测试一致；完整 happy-path 因账户余额耗尽未跑完（PARTIAL） |
| RC6 | Research Intelligence 架构 | 架构目标确立，证据系统按 RC6.1–RC6.3 逐项落地 |
| RC6.1 | Evidence Graph | PASS（数据模型 + v12 迁移 + 服务层 + 验证规则 + 测试） |
| RC6.2 | Literature Verification | PASS（真实文献 API 验证通过，六状态 + 证据图集成） |
| RC6.3 | PDF Evidence Extraction | 主体 PASS；OCR / 复杂版面 / 印刷页码为 PARTIAL |

> **阶段结论的口径说明**：各阶段「PASS」指该阶段在**其所声明的验收范围内**达成；不同阶段的测试集合不同，**不可简单相加**后宣称为全项目测试总数。逐阶段的目标、设计、核心文件、测试结果与遗留问题见《开发状态》文档。

---

## 6. 当前完成度

### 6.1 版本状态

- **应用版本号**：`0.1.2-rc1`（见 `apps/desktop/src-tauri/tauri.conf.json` 与 `apps/desktop/src-tauri/Cargo.toml`）。
- **根工作区版本**：`0.1.0`（见 `package.json`，monorepo 工作区声明）。
- **历史发行**：存在 `0.1.0` 发行物与 `0.1.1-rc1` 内部测试候选（据 `RELEASE_READINESS_REPORT.md`、`docs/audit/RELEASE_0.1.1_RC1_ACCEPTANCE.md`）。
- **当前性质**：**内部测试候选，未签名、未对外公开分发**。

### 6.2 完成度总体判断

| 能力域 | 完成度 | 说明 |
|---|---|---|
| 后端基础设施（Sidecar、SQLite、事件契约、迁移机制） | **已完成并稳定** | 迁移机制可上/下滚动，Schema 现为 v13；离线回归 320 通过 |
| Harness 执行内核（会话、规划、DAG 调度、Agent 执行、工具、SSE、终止语义、隔离恢复） | **主体完成** | 关键可靠性缺陷已修复；存在 13 项既有测试签名失败（见下） |
| 论文工作台（章节、文献检索、引用、DOCX） | **主体完成** | 真实链路曾通过 RC1 验收 |
| 证据系统（Evidence Graph / 文献核验 / PDF 提取） | **核心完成** | 三阶段验收 PASS；OCR 与复杂版面为 PARTIAL |
| 真实模型端到端全链路验收 | **PARTIAL** | 曾因账户余额耗尽未跑完完整 happy-path；受外部余额/网络约束 |
| OCR / 复杂 PDF 版面 / 印刷页码识别 | **PARTIAL** | 依赖缺失或仅启发式实现，已明确声明 |
| 论点与证据的语义验证（RC6.4） | **PLANNED** | 尚未实施 |
| 多 Agent 自动审稿（RC6.5） | **PLANNED** | 尚未实施 |
| 研究质量评价（RC6.6） | **PLANNED** | 尚未实施 |

### 6.3 必须披露的已知问题（不隐去）

1. **RC5.1 既有测试签名问题（13 项失败）**：`tests/unit/test_rc5_harness_reliability.py` 中 13 项失败，根因是未提交的 RC5.1 测试里 `FakeAgentRunner.start()` 签名缺少 `dag_id` 参数，与 `runtime/harness/dag_scheduler.py` 的调用不匹配（实际调用传入 `dag_id`、`agent_name`）。本次审计**已复现**（`13 failed, 5 passed`）。**该问题属既有未提交工作的内部不一致，与 RC6.1–RC6.3 无关，本次未修复**（避免越界改动）。
2. **发行包依赖缺陷**：RC1 验收报告记录，正式发行包 Python 环境曾漏打包 `fastmcp-slim[client]` 的传递依赖（`py-key-value-aio`、`exceptiongroup`），导致 Agent 运行时无法启动。属**打包缺陷**，非功能缺失，须在正式分发前修复并重新打包。
3. **真实外部依赖**：文献核验依赖 Crossref / OpenAlex 外网可达性；模型执行依赖 DeepSeek 账户余额与配额。网络/余额受限时相关测试按设计**跳过并标记 BLOCKED**，不伪造成功。

---

## 7. 主要技术特点

1. **统一事件契约 `rf.task.event.v1`**：OpenHands SDK 原始事件被映射为统一的产品事件契约，UI、持久化、审计均消费同一套事件，来源（runtime）可区分。
2. **真实优先，拒绝伪造**：所有模型调用、工具执行、文献检索、PDF 解析均为真实执行；无法执行的场景显式标记失败/跳过，不以模拟数据冒充。
3. **终态不可变语义**：任务与 DAG 在 `completed / failed / cancelled / interrupted / partial` 等终态后不可被改写，从存储层杜绝「失败被标成功」。
4. **证据不自我声明**：证据的 `verified` 状态需由真实证明（真实注册机构核验、原文命中、页码可查、人工复核等）支撑，服务层强制拒绝无证明的自声明验证。
5. **物理页与印刷页严格区分**：PDF 证据的 `page_number` 恒为物理页，印刷页码仅在真实识别到时赋值，绝不把物理页码冒充印刷页码。
6. **本地优先的多进程架构**：桌面壳（Tauri 2）只做转发，全部后端能力由本地 Sidecar 承载，UI 不直接调用模型，密钥不进入前端。
7. **安全默认**：命令白名单、路径越界防护、密钥 DPAPI 加密与全链路脱敏、SSE 来源校验与启动令牌鉴权。

---

## 8. 交付文档导航

本套交付文档共 4 份，建议按下列顺序阅读：

| 顺序 | 文档 | 内容 |
|---|---|---|
| 1 | `docs/delivery/RESEARCHFORGE_PROJECT_OVERVIEW.md`（本文档） | 项目介绍、定位、功能概览、开发阶段、当前完成度、主要技术特点 |
| 2 | `docs/delivery/RESEARCHFORGE_TECHNICAL_DESIGN.md` | 完整系统架构、技术栈、Harness 执行机制、Agent 设计、Provider 网关、数据库设计、证据系统、模块调用关系 |
| 3 | `docs/delivery/RESEARCHFORGE_DEVELOPMENT_STATUS.md` | RC1–RC6.3 阶段进度、已实现功能矩阵、测试结果、当前限制、遗留问题、后续计划 |
| 4 | `docs/delivery/RESEARCHFORGE_DELIVERY_README.md` | 文档导航、项目目录结构、阅读方式、适用范围与审计日期 |

> 所有技术结论均可追溯到实际代码、实际测试或既有验收报告。无法核实的内容在文档中明确标记为 **NOT VERIFIED**。

# ResearchForge — 长期开发总纲（Master Development Plan）

- **创建**：2026-11-26
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`
- **维护规则**：每完成一个阶段，更新本文档的状态、交付物和验收证据。

## 1. 产品定位

ResearchForge 是一个**科研智能体 Harness 平台**：用户输入科研主题或研究任务，系统自主完成
科研任务规划、文献检索与真实性核验、PDF 解析与证据提取、论点与证据关系验证、多 Agent 学术
审稿、论文质量评价、论文初稿生成、根据审稿意见自动修订，并全程保存项目、任务、证据和版本历史。

ResearchForge **不是**聊天机器人或论文生成器，而是具备真实工具执行、专业 Agent 协作、学术证据
追溯和质量控制能力的科研工作平台。**核心原则：每个重要论点都能追溯到真实来源；不得伪造
DOI、页码、作者、来源或验证结果；不得用模拟/静态内容冒充真实执行。**

## 2. 当前系统架构

```
UI (apps/web, apps/desktop) / Contracts (packages/contracts)
        │
  Sidecar (runtime/sidecar) — HTTP 服务、Store（SQLite，增量迁移 v5→v15）
        │
  Harness (runtime/harness) — Orchestrator、AgentRegistry、DagScheduler、AgentRunner
  Provider (runtime/llm_provider) — DeepSeek 官方 API（真实调用）
        │
  Thesis (runtime/thesis) — 学术证据与写作层：
    evidence_graph (RC6.1) · literature_verify (RC6.2) · pdf_extractor (RC6.3)
    claim_verifier (RC6.4) · review_engine (RC6.5) · quality_evaluator (RC6.6)
    research_workflow (RC7) · paper_reviser (RC8) · review/bibliography/docx/writing
  Research (runtime/research) — 工作流、预算、数值核验、GPU/技能/manifest
```

**数据持久化**：SQLite，`SCHEMA_VERSION = 32`（RC1–RC10 至 v22，RC12–RC20 增量至 v32），所有迁移增量、可回滚、幂等。
**关键不变量**：证据真实性、验证不可自我声明、历史追加不覆盖、迁移不丢旧数据。

## 3. 已完成阶段

| 阶段 | 名称 | 状态 | 核心交付 | 验收证据 |
|---|---|---|---|---|
| RC1 | Conversation Workspace | PASS | 对话工作区 | `docs/acceptance/RC1_*` |
| RC2 | Provider Gateway / Harness | PASS | 真实模型接入、Harness | `RC2_*` |
| RC3 | 模型接入问题定位 | PASS | 问题诊断 | `RC3_*` |
| RC4 | DeepSeek 官方 API 真实执行 | PASS | 真实 API 执行 | `RC4_*` |
| RC5 | DAG Multi-Agent Scheduler | PASS | DAG 调度器 | `RC5_*` |
| RC5.1 | Harness Reliability | PARTIAL | 可靠性（13 项测试待修，范围外） | `RC5.1_*` |
| RC6.1 | Evidence Graph | PASS | 证据图核心、v12 | `RC6.1_EVIDENCE_GRAPH_REPORT.md` |
| RC6.2 | Literature Verification | PASS | 文献核验、v（Crossref/OpenAlex） | `RC6.2_LITERATURE_VERIFICATION_REPORT.md` |
| RC6.3 | PDF Evidence Extraction | PASS（OCR PARTIAL） | PDF 解析、证据提取、v13 | `RC6.3_EVIDENCE_EXTRACTION_REPORT.md` |
| RC6.4 | Claim Verification | PASS（真实模型 BLOCKED） | 论点验证引擎、v14 | `RC6.4_CLAIM_VERIFICATION_REPORT.md` |
| RC6.5 | Multi-Agent Academic Review | PASS（真实模型 BLOCKED） | 多 Agent 审稿、v15 | `RC6.5_MULTI_AGENT_REVIEW_REPORT.md` |
| RC6.6 | Research Quality Evaluation | PASS | 论文质量评价引擎、v16 | `RC6.6_RESEARCH_QUALITY_EVALUATION_REPORT.md` |
| RC7 | Research Workflow Automation | PASS（完整润色初稿 PARTIAL） | 端到端科研工作流、v17 | `RC7_RESEARCH_WORKFLOW_REPORT.md` |
| RC8 | Intelligent Paper Revision | PASS | 证据驱动修订、版本链、重验证、v18 | `RC8_INTELLIGENT_REVISION_REPORT.md` |
| RC9 | Research Project Management | PASS | 科研项目管理、v19–v21 | `RC9_RESEARCH_PROJECT_MANAGEMENT_REPORT.md` |
| RC10 | Productization & Release | PASS（生产安装/升级演练 PARTIAL） | 发布运维基础、v22 | `RC10_PRODUCTIZATION_RELEASE_REPORT.md` |
| RC12 | 科研项目与工作区基础 | PASS | 项目/工作区、v24 | `docs/architecture/rc12_20/` |
| RC13 | 文献检索与知识引擎 | PASS（真实外部 API NOT VERIFIED） | 检索/去重/元数据/文献库、v25 | `docs/architecture/rc12_20/` |
| RC14 | Evidence Graph | PASS | 实体、关系、溯源、v26 | `docs/architecture/rc12_20/` |
| RC15 | 智能研究设计 | PASS | 问题/假设/变量/实验设计、v27 | `docs/architecture/rc12_20/` |
| RC16 | 数据分析与实验引擎 | PASS | 隔离执行、统计、图表、复现、v28 | `docs/architecture/rc12_20/` |
| RC17 | 论文写作引擎 | PASS（后端；UI NOT VERIFIED） | 大纲/章节/版本/DOCX/PDF、v29 | `docs/architecture/rc17/` |
| RC18 | 论文质量验证 | PASS | 质量门禁、返工清单、历史、v30 | `docs/architecture/rc18/` |
| RC19 | 多 Agent 协同 | PASS | 并发、冲突、重试、成本字段、v31 | `docs/architecture/rc19/` |
| RC20 | 完整科研闭环 | PASS | 8 步编排、断点恢复、真实导出、v32 | `docs/architecture/rc20/` |

## 4. 当前能力边界

**已具备（确定性、可离线测试）**：
- 证据图：Claim/Evidence/Source/Locator/Citation/Verification 完整实体与关系。
- 文献核验：真实注册机构（Crossref/OpenAlex）DOI/标题/作者/年份/期刊匹配。
- PDF 解析：真实逐页文本、章节/段落、印刷页区分、扫描检测、文档哈希；**OCR 未完成（PARTIAL）**。
- 论点验证：确定性规则分析器，四类判定，无关键词即可 SUPPORTS。
- 多 Agent 审稿：5 角色、审稿 DAG、并行、冲突检测、严重度、证据溯源。
- 论文质量评价：10 维度确定性规则评分、证据引用、风险等级、需评估维度如实标记、改进建议。
- 端到端科研工作流：10 阶段真实编排，DAG 依赖、断点恢复、失败重试、审批门、进度、产物落盘。
- 科研项目管理（RC9）：项目生命周期、计划/里程碑、文献收藏与知识库、研究日志、进度聚合、导入导出、快照/恢复、版本视图、项目级隔离。
- 产品化与发布运维（RC10）：发布清单、健康检查、运行指标、发布前检查、已校验 SQLite 备份/恢复（`backup_runs` 留痕）。
- 论文写作引擎（RC17）：大纲、章节写作、版本链、写作运行记录、DOCX/PDF 导出。
- 论文质量门禁（RC18）：引用/claim/locator/章节/评分规则裁决，追加式历史与返工清单。
- 多 Agent 协同（RC19）：4 个审稿 Agent 并发、重试、失败隔离、冲突检测、运行/任务持久化。
- 完整科研闭环（RC20）：文献→证据→设计→分析→写作→质量→审稿→交付，缺失输入显式 blocked，支持断点恢复。

**受限 / 未完成**：
- **真实模型分析路径 BLOCKED**（RC6.4/RC6.5）：环境 API 凭据（ARK）与默认端点（DeepSeek）不匹配，
  返回 401/404；适配需改官方 API 配置，未在阶段内处理，**不得描述为真实模型验证已通过**。
- **OCR（RC6.3）PARTIAL**：缺 OCR 依赖，仅扫描检测。
- **RC5.1**：13 项既有测试失败未修（明确范围外，不伪装通过）。
- 论文完整润色初稿（RC7 draft 阶段需模型）需模型（BLOCKED）。
- **RC10 生产环境真实安装/升级演练 PARTIAL**：确定性运维/发布基础已实现并通过测试，但本环境未对打包产物执行真实安装/升级，**不得据此宣称生产环境可用**。
- **RC9 科研项目管理已完成并验收（PASS）**：`ResearchProjectService`、项目生命周期、计划/里程碑、文献收藏与
  知识库、研究日志、进度聚合、导入导出、快照/恢复、版本视图、项目级隔离边界；`SCHEMA_VERSION` 增至 v21。
  范围与复用关系见 `docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md`。
- **RC8 智能论文修订已完成**：确定性、证据驱动修订（审稿意见→锚定动作→版本链→重验证），不依赖模型。
- **RC17–RC20 前端面板 NOT VERIFIED**：已提供 HTTP/TS/桌面客户端方法，但质量门禁、协作与闭环可视化面板尚未实现。
- **真实模型调用 NOT VERIFIED**：本机无可用 DeepSeek 凭据；RC17 写作、RC19 审稿的模型路径未做真实验证。

## 5. 未来开发阶段

### RC6.6 — Research Quality Evaluation（论文质量评价引擎）✅ 已完成
- **状态**：**PASS**。10 维度确定性规则评分，每分数带依据与证据引用；无法从图客观判定的维度
  （研究创新性、研究局限性披露、无 DOI 文献质量）标记 `REQUIRES_ASSESSMENT`，不伪造总分。
- **依赖**：RC6.1–RC6.5（证据图、claim 验证、审稿结果作为评分输入）。
- **验收证据**：`docs/acceptance/RC6.6_RESEARCH_QUALITY_EVALUATION_REPORT.md`。
- **遗留**：正文类维度需人工/模型评估后补全。

### RC7 — Research Workflow Automation（端到端科研自动化）✅ 已完成
- **状态**：**PASS**。10 阶段科研流水线（plan→literature→verify→pdf→evidence→methodology→
  claim_verify→review→审批→quality→draft）真实编排执行，含 DAG 依赖、断点恢复、失败重试、
  用户审批门、进度查询、产物落盘。确定性阶段 + 真实 Crossref 全部真实执行。
- **依赖**：RC6.1–RC6.6 全链。
- **验收证据**：`docs/acceptance/RC7_RESEARCH_WORKFLOW_REPORT.md`。
- **遗留**：draft 完整润色初稿需真实模型（环境 BLOCKED），当前为确定性组装。

### RC8 — Intelligent Paper Revision（智能论文修订）✅ 已完成
- **状态**：**PASS**。审稿问题按类别映射为确定性修订动作（`assertion_not_established`→CLARIFY，
  `evidence_missing`/`numeric_inconsistency`/`source_unverified`/`locator_missing`→FLAG），锚定真实论点文本；
  原稿作为不可变版本（v0）、修订稿为 v1（append-only 版本链），真实 before/after diff；修订后重跑 RC6.4 Claim
  Verification（append-only）与 RC6.6 质量评价。绝不重写数据/数字/证据，不伪造引用。v18 迁移纯增量。
- **验收证据**：`docs/acceptance/RC8_INTELLIGENT_REVISION_REPORT.md`、`docs/architecture/RC8_INTELLIGENT_REVISION_DESIGN.md`。
- **目标**：审稿问题 → 论文位置映射 → 修改计划 → 修改段落 → 保留原文版本 → 前后对比 → 检查引用/证据仍成立
  → 重新 Claim Verification → 重新质量评价。
- **要求**：不擅自改无问题内容、保留历史、修改后必须重验证、不编造引用/证据。
- **依赖**：RC6.5（审稿）、RC6.6（评价）、RC7（论文产物）、Docx 编辑能力。

### RC9 — Research Project Management（项目管理）
- **状态**：**PASS**（当前唯一产品主开发阶段，已完成并验收）。详细范围、复用关系、子阶段、验收标准见
  `docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md`；路线一致性见
  `docs/roadmap/ROADMAP_CONSISTENCY_AUDIT.md`。
- **交付**：`runtime/thesis/project_manager.py`（`ResearchProjectService`，确定性、不依赖模型）；
  `runtime/sidecar/store.py` **v19/v20/v21 增量迁移**（项目生命周期列 + `project_phases`/`project_milestones`/
  `project_collection_items`/`project_logs`/`project_snapshots` 表及索引）；`runtime/sidecar/server.py`
  `/v1/projects*` 管理路由。RC6/RC7/RC8 领域模块零改动，RC9 只做组织、聚合、隔离与持久化。
- **目标**：多项目管理、阶段/里程碑、知识库、文献收藏、证据图查询、研究日志、任务进度、论文版本管理、
  多会话恢复、数据导入导出。
- **要求**：清晰项目归属与权限边界。
- **依赖**：RC7（任务/项目）、RC8（版本）。
- **验收证据**：`docs/acceptance/RC9_RESEARCH_PROJECT_MANAGEMENT_REPORT.md`。
- **测试**：RC9 专项单元+集成 **86 passed**；回归（RC6–RC8 + RC1 + RC9）**306 passed**（4 条 realnetwork 单列）。
- **遗留**：项目级权限深度、里程碑对齐口径需人工决策；真实模型路径环境 BLOCKED（不阻塞 RC9）。

### RC10 — Productization & Release（产品化与发布）
- **状态**：**PASS**（产品化与发布运维基础已验收）。**生产环境真实安装/升级演练 PARTIAL**（本环境未对打包产物执行）。
- **交付**：`runtime/ops/release.py`（`ReleaseService`：发布清单、健康、指标、发布前检查、已校验 SQLite 备份/恢复）；
  `runtime/sidecar/store.py` **v22 迁移**（`backup_runs` 表 + 备份/恢复/指标 store 方法）；`runtime/sidecar/server.py`
  `/v1/release*` 路由。复用既有密钥安全（DPAPI）、模型配置、Agent/MCP、预算防护、审计能力，不重造。
- **目标**：发布清单、健康检查、运行指标、发布前检查、备份恢复、部署安装升级发布。
- **要求**：不得仅凭开发环境运行成功就宣称生产可用。
- **依赖**：RC1–RC9 全部。
- **验收证据**：`docs/acceptance/RC10_PRODUCTIZATION_RELEASE_REPORT.md`。
- **测试**：RC10 专项单元+集成 **22 passed**；回归（RC1–RC9 + RC10）**328 passed**（4 条 realnetwork 单列）。
- **遗留**：生产环境真实安装/升级演练未执行（PARTIAL）；既有 PostgreSQL 运维面与本地 SQLite 并存；真实模型路径环境 BLOCKED（不阻塞 RC10）。

## 6. 每阶段统一验收标准

每个阶段必须提供：实际修改文件、新增功能、架构变化、数据库变化、单元测试、集成测试、真实 API 测试、
失败场景测试、回归测试、真实运行证据、未完成项目、风险、PASS/PARTIAL/BLOCKED 结论。
**离线测试、真实模型测试、真实外部 API 测试必须分开报告。不允许用 Mock/静态 JSON/模拟 API 冒充真实执行。**

## 7. 阶段依赖关系

```
RC6.1 → RC6.2 → RC6.3 → RC6.4 → RC6.5 → RC6.6
                                          ↓
RC1–RC5.1 ───────────────────────────→ RC7 → RC8 → RC9 → RC10
```
- RC6.6 依赖 RC6.1–RC6.5（证据、验证、审稿结果作为评价输入）。
- RC7 依赖 RC6.6 及全链（工作流串联各能力）。
- RC8 依赖 RC7 的论文产物与 RC6.5/RC6.6 的重验证。
- RC9 依赖 RC7/RC8 的项目与版本。
- RC10 依赖全部能力。

## 8. 风险与未解决问题

1. **真实模型路径 BLOCKED（高）**：RC6.4/RC6.5 的模型分析因凭据/端点不匹配不可用。需确认正确端点/接入点；
   在此之前，模型相关能力仅确定性部分可用，必须如实标注，不得伪报。
2. **RC5.1 遗留 13 项测试失败（中）**：明确范围外，未修，不伪装通过。
3. **OCR 缺失（中）**：扫描件无法转文字，影响含扫描文献的完整证据链。
4. **评分与修订的"真实执行"边界（中）**：RC6.6/RC8 涉及打分与改写，须以规则+证据驱动，避免模型随意生成。
5. **产品化发布风险（高）**：RC10 需真实部署/安装/升级验证，不得以开发环境成功替代生产验收。
6. **数据库迁移累积（低-中）**：迁移持续增量，需保持幂等/可回滚/不丢数据，每阶段验证完整性。

## 9. 交付物索引

- 阶段验收报告：`docs/acceptance/`
- 架构设计：`docs/architecture/`
- 对外交付：`docs/delivery/`
- 阶段状态：`docs/roadmap/RESEARCHFORGE_RELEASE_TRACKER.md`

## 10. 路线变更记录

| 日期 | 变更 | 依据 |
|---|---|---|
| 2026-11-26 | 完成 RC1–RC8 路线一致性审计，修正架构图与 `SCHEMA_VERSION`（v15 → v18）滞后描述 | `ROADMAP_CONSISTENCY_AUDIT.md` |
| 2026-11-26 | 正式立项 RC9 Research Project Management 为唯一当前产品主开发阶段，补全其功能边界、复用关系、子阶段与验收标准；实现尚未开始（NOT VERIFIED） | `RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md` |
| 2026-11-26 | RC9 完成开发并验收通过（PASS）：`ResearchProjectService` + v19–v21 增量迁移 + `/v1/projects*` 路由；`SCHEMA_VERSION` v18 → v21；RC9 专项 86 passed、回归 306 passed | `RC9_RESEARCH_PROJECT_MANAGEMENT_REPORT.md` |
| 2026-11-27 | RC10 完成开发并验收通过（PASS，生产安装/升级演练 PARTIAL）：`runtime/ops/release.py`（`ReleaseService`）+ v22 迁移（`backup_runs`）+ `/v1/release*` 路由；`SCHEMA_VERSION` v21 → v22；RC10 专项 22 passed、回归 328 passed | `RC10_PRODUCTIZATION_RELEASE_REPORT.md` |
| 2026-11-26 | 显式并列两份 P 技术架构专项路线（v2 分层实现 P1–P8；audit DSH 迁移 P0–P7），标注差异，明确 RC 为主线、P 为专项、DSH 未验证前不认定为最终 Runtime | `ROADMAP_CONSISTENCY_AUDIT.md` §4 |
| 2026-11-26 | 确立研发治理窗口：主开发窗口（规划/开发/测试/修复）、独立审核窗口（架构/代码审查、验收复核）、GitHub + 分支 + PR 合并、重大架构调整须项目负责人批准 | 任务书 §八 |

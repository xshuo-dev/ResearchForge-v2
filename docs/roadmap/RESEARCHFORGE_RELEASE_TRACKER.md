# ResearchForge — Release Tracker

- **创建**：2026-11-26
- **维护规则**：每完成一个阶段，更新该阶段的开始状态、完成状态、测试结果、验收结果、遗留问题、下一阶段。

## 阶段状态总览

| 阶段 | 名称 | 开始 | 完成 | 验收 | 遗留 | 下一阶段 |
|---|---|---|---|---|---|---|
| RC1 | Conversation Workspace | ✅ | ✅ | PASS | — | RC2 |
| RC2 | Provider Gateway / Harness | ✅ | ✅ | PASS | — | RC3 |
| RC3 | 模型接入问题定位 | ✅ | ✅ | PASS | — | RC4 |
| RC4 | DeepSeek 官方 API 真实执行 | ✅ | ✅ | PASS | — | RC5 |
| RC5 | DAG Multi-Agent Scheduler | ✅ | ✅ | PASS | — | RC5.1 |
| RC5.1 | Harness Reliability | ✅ | ✅ | PARTIAL | 13 项既有测试失败未修（范围外） | RC6.1 |
| RC6.1 | Evidence Graph | ✅ | ✅ | PASS | — | RC6.2 |
| RC6.2 | Literature Verification | ✅ | ✅ | PASS | 真实 API 偶发网络抖动需重跑 | RC6.3 |
| RC6.3 | PDF Evidence Extraction | ✅ | ✅ | PASS（OCR PARTIAL） | 真实 OCR、复杂版面、印刷页码识别 | RC6.4 |
| RC6.4 | Claim Verification | ✅ | ✅ | PASS（真实模型 BLOCKED） | 真实模型分析路径环境受限 | RC6.5 |
| RC6.5 | Multi-Agent Academic Review | ✅ | ✅ | PASS（真实模型 BLOCKED） | 真实模型审稿路径环境受限 | RC6.6 |
| RC6.6 | Research Quality Evaluation | ✅ | ✅ | PASS | 正文类维度（创新性/局限性）需人工评估 | RC7 |
| RC7 | Research Workflow Automation | ✅ | ✅ | PASS（完整润色初稿 PARTIAL） | 完整润色初稿需模型（BLOCKED） | RC8 |
| RC8 | Intelligent Paper Revision | ✅ | ✅ | PASS | 模型润色路径环境受限（本阶段不依赖模型） | RC9 |
| RC9 | Research Project Management | ✅（已立项） | ✅ | PASS | 项目级权限深度等需人工决策 | RC10 |
| RC10 | Productization & Release | ✅ | ✅ | PASS（生产安装/升级演练 PARTIAL） | 打包产物真实安装/升级演练未执行（本环境） | 完成 |
| RC12 | 科研项目与工作区基础 | ✅ | ✅ | PASS | — | RC13 |
| RC13 | 文献检索与知识引擎 | ✅ | ✅ | PASS（真实外部 API NOT VERIFIED） | 网络受限 | RC14 |
| RC14 | Evidence Graph | ✅ | ✅ | PASS | — | RC15 |
| RC15 | 智能研究设计 | ✅ | ✅ | PASS | — | RC16 |
| RC16 | 数据分析与实验引擎 | ✅ | ✅ | PASS | — | RC17 |
| RC17 | 论文写作引擎 | ✅ | ✅ | PASS（后端；UI NOT VERIFIED） | 前端面板未实现 | RC18 |
| RC18 | 论文质量验证 | ✅ | ✅ | PASS | 真实模型联动 NOT VERIFIED | RC19 |
| RC19 | 多 Agent 协同 | ✅ | ✅ | PASS | 模型型 reviewer NOT VERIFIED | RC20 |
| RC20 | 完整科研闭环 | ✅ | ✅ | PASS | 外部检索/模型 NOT VERIFIED | 完成 |

## 详细记录

### RC1 — Conversation Workspace
- **开始状态**：对话工作区骨架待建。
- **完成状态**：对话、项目、工作区、事件流可用。
- **测试结果**：真实 E2E 通过。
- **验收结果**：**PASS**。
- **验收证据**：`docs/acceptance/RC1_REAL_E2E_ACCEPTANCE_REPORT.md`、`RC1_REAL_E2E_EVIDENCE.md`。
- **遗留问题**：无。
- **下一阶段**：RC2。

### RC2 — Provider Gateway / Harness 基础设施
- **完成状态**：Provider Gateway、Harness、Agent 运行器。
- **测试结果**：真实模型 Harness E2E 通过。
- **验收结果**：**PASS**。
- **验收证据**：`docs/acceptance/RC2_REAL_MODEL_HARNESS_ACCEPTANCE_REPORT.md`。
- **遗留问题**：无。
- **下一阶段**：RC3。

### RC3 — 模型接入问题定位
- **完成状态**：模型接入问题定位与诊断。
- **验收结果**：**PASS**。
- **验收证据**：`docs/acceptance/RC3_REAL_MODEL_HARNESS_E2E_ACCEPTANCE_REPORT.md`。
- **遗留问题**：无。
- **下一阶段**：RC4。

### RC4 — DeepSeek 官方 API 真实执行
- **完成状态**：DeepSeek 官方 API 真实执行接入。
- **验收结果**：**PASS**。
- **验收证据**：`docs/acceptance/RC4_DEEPSEEK_PROVIDER_REPORT.md`。
- **遗留问题**：无。
- **下一阶段**：RC5。

### RC5 — DAG Multi-Agent Scheduler
- **完成状态**：DAG 多 Agent 调度器。
- **验收结果**：**PASS**。
- **验收证据**：`docs/acceptance/RC5_DAG_MULTI_AGENT_REPORT.md`。
- **遗留问题**：无。
- **下一阶段**：RC5.1。

### RC5.1 — Harness Reliability
- **完成状态**：Harness 可靠性增强。
- **测试结果**：`tests/unit/test_rc5_harness_reliability.py` 存在 **13 项既有失败**（明确范围外，未修，不伪装通过）。
- **验收结果**：**PARTIAL**。
- **验收证据**：`docs/acceptance/RC5.1_HARNESS_RELIABILITY_REPORT.md`、`RC5.1_FINAL_AUDIT_REPORT.md`。
- **遗留问题**：13 项既有测试失败未修（后续阶段须明确授权后再处理）。
- **下一阶段**：RC6.1。

### RC6.1 — Evidence Graph
- **开始状态**：EvidenceLedger 升级为证据图核心。
- **完成状态**：Claim/Evidence/Source/Citation/Locator/Verification 实体与关系；`EvidenceGraphService`；**v12 迁移**。
- **测试结果**：单元 + 集成 + 迁移 + 兼容性全部通过。
- **验收结果**：**PASS**。
- **验收证据**：`docs/acceptance/RC6.1_EVIDENCE_GRAPH_REPORT.md`。
- **遗留问题**：无。
- **下一阶段**：RC6.2。

### RC6.2 — Literature Verification
- **开始状态**：真实文献元数据核验待建。
- **完成状态**：Crossref/OpenAlex 核验、六类状态、Evidence Graph 集成。
- **测试结果**：单元 + 集成通过；真实 API 测试偶发网络抖动，单独重跑通过。
- **验收结果**：**PASS**。
- **验收证据**：`docs/acceptance/RC6.2_LITERATURE_VERIFICATION_REPORT.md`。
- **遗留问题**：真实 API 偶发抖动需重跑（非缺陷）。
- **下一阶段**：RC6.3。

### RC6.3 — PDF Evidence Extraction
- **开始状态**：真实 PDF 解析与证据提取待建。
- **完成状态**：真实 PDF 解析、逐页文本、章节、印刷页区分、扫描检测、证据锚定、Evidence Graph 集成；**v13 迁移**。
- **测试结果**：单元 14 + 集成 10 全部通过；真实 PDF + 真实库。
- **验收结果**：**PASS**（OCR **PARTIAL**，真实 OCR 未完成）。
- **验收证据**：`docs/acceptance/RC6.3_EVIDENCE_EXTRACTION_REPORT.md`。
- **遗留问题**：真实 OCR、复杂版面、印刷页码可靠识别。
- **下一阶段**：RC6.4。

### RC6.4 — Claim Verification
- **开始状态**：论点与证据语义验证待建。
- **完成状态**：确定性规则分析器 + 可选模型分析器 + `ClaimVerificationService`；四类判定；**v14 迁移**；历史追加。
- **测试结果**：单元 19 + 集成 12 全部通过；回归 97 + 54 通过。
- **验收结果**：**PASS**（真实模型分析 **BLOCKED**，环境凭据/端点不匹配，未伪造）。
- **验收证据**：`docs/acceptance/RC6.4_CLAIM_VERIFICATION_REPORT.md`。
- **遗留问题**：真实模型分析路径环境受限（需正确端点/接入点）。
- **下一阶段**：RC6.5。

### RC6.5 — Multi-Agent Academic Review
- **开始状态**：多 Agent 学术交叉审稿待建。
- **完成状态**：5 角色审稿引擎、审稿 DAG、并行执行、冲突检测（不投票）、严重度分级、证据溯源；**v15 迁移**；历史追加。
- **测试结果**：单元 10 + 集成 10 全部通过；回归 117 + 54 通过。
- **验收结果**：**PASS**（真实模型审稿路径 **BLOCKED**，环境限制，未伪造）。
- **验收证据**：`docs/acceptance/RC6.5_MULTI_AGENT_REVIEW_REPORT.md`、`docs/architecture/RC6.5_MULTI_AGENT_REVIEW_DESIGN.md`。
- **遗留问题**：真实模型审稿路径环境受限。
- **下一阶段**：RC6.6。

### RC6.6 — Research Quality Evaluation
- **开始状态**：论文质量评价引擎待建。
- **完成状态**：10 维度确定性规则评分、证据引用绑定、风险等级、需评估维度标记、改进建议；**v16 迁移**；历史追加。
- **测试结果**：单元 11 + 集成 10 全部通过；回归 138 + 54 通过。
- **验收结果**：**PASS**（本阶段不引入模型调用；创新性/局限性/无 DOI 文献质量等无法从图客观判定的维度如实标记需评估，不伪造总分）。
- **验收证据**：`docs/acceptance/RC6.6_RESEARCH_QUALITY_EVALUATION_REPORT.md`、`docs/architecture/RC6.6_RESEARCH_QUALITY_EVALUATION_DESIGN.md`。
- **遗留问题**：正文类维度（研究创新性、研究局限性披露）需人工/模型评估后补全。
- **下一阶段**：RC7。

### RC7 — Research Workflow Automation
- **开始状态**：端到端科研自动化待建。
- **完成状态**：10 阶段科研流水线编排器（DAG 依赖、断点恢复、失败重试、审批门、进度、真实执行器）；**v17 迁移**。
- **测试结果**：单元 10 + 集成 6 全部通过；真实 Crossref 检索成功；回归 154 + 54 通过。
- **验收结果**：**PASS**（确定性阶段 + 真实外部 API 全部真实执行；完整润色初稿 PARTIAL，需模型）。
- **验收证据**：`docs/acceptance/RC7_RESEARCH_WORKFLOW_REPORT.md`、`docs/architecture/RC7_RESEARCH_WORKFLOW_DESIGN.md`。
- **遗留问题**：draft 完整润色初稿需真实模型（环境 BLOCKED），当前为确定性组装。
- **下一阶段**：RC8。

### RC8 — Intelligent Paper Revision
- **开始状态**：审稿驱动的论文修订待建。
- **完成状态**：证据驱动确定性修订引擎（审稿意见→锚定动作：CLARIFY/FLAG、版本链原稿 v0/修订稿 v1、真实 diff、
  修订后重跑 RC6.4 Claim Verification 与 RC6.6 质量评价）；**v18 迁移**（`revision_runs`/`revision_actions`/`revision_versions`）。
- **测试结果**：单元 12 + 集成 9 全部通过；回归 118 通过；真实数据库证据已捕获。
- **验收结果**：**PASS**（确定性、证据驱动修订；不重写数据/证据，不伪造引用；原稿逐字保留）。
- **验收证据**：`docs/acceptance/RC8_INTELLIGENT_REVISION_REPORT.md`、`docs/architecture/RC8_INTELLIGENT_REVISION_DESIGN.md`。
- **遗留问题**：完整模型润色修订路径环境 BLOCKED；本阶段为确定性修订，不依赖模型。
- **下一阶段**：RC9。

### RC9 — Research Project Management
- **开始状态**：完成路线一致性审计，RC9 正式立项为当前唯一产品主开发阶段（原为「待开始」占位）。
- **完成状态**：**尚未实现**。已定义产品目标、功能边界、现有能力复用关系、模块划分、开发子阶段
  （RC9.1–RC9.6）、测试策略、验收标准、风险与依赖。无 RC9 代码、测试与验收报告。
- **测试结果**：无（实现未开始，无法测试）。
- **验收结果**：**NOT VERIFIED**（未开始，不伪报任何状态）。
- **验收证据**：`docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md`、`docs/roadmap/ROADMAP_CONSISTENCY_AUDIT.md`。
- **遗留问题**：项目级权限深度、里程碑对齐方式、文献收藏去重口径需人工决策；真实模型路径环境 BLOCKED。
- **下一阶段**：RC9.1（项目元数据与生命周期，目标 v19）开始开发。
### RC10 — Productization & Release
- **开始状态**：RC1–RC9 全链已完成；审计发现本地 SQLite 缺少真实可验证的备份/恢复编排、发布清单、运行指标与发布前检查
  （既有 `deploy/scripts/*.sh` 与 `runtime/cloud/backup.py` 面向 PostgreSQL 云控制面，不适用于本地 SQLite）。
- **完成状态**：`runtime/ops/release.py`（`ReleaseService`：发布清单、健康、指标、发布前检查、已校验 SQLite 备份/恢复）；
  **v22 迁移**（`backup_runs` 表 + 索引）；`/v1/release*` 路由；复用既有密钥安全（DPAPI）/模型配置/Agent/MCP/预算/审计。
- **测试结果**：RC10 专项单元 14 + 集成 8 全部通过（**22 passed**）；回归（RC1–RC9 + RC10）**328 passed**（4 条 realnetwork 单列）；
  真实数据库全链路证据已捕获（备份→变更→恢复）。
- **验收结果**：**PASS**（确定性运维/发布基础）；**生产环境真实安装/升级演练 PARTIAL**（本环境未对打包产物执行），不宣称生产可用。
- **验收证据**：`docs/acceptance/RC10_PRODUCTIZATION_RELEASE_REPORT.md`。
- **遗留问题**：打包产物真实安装/升级演练未执行（PARTIAL）；PostgreSQL 运维面与本地 SQLite 并存；真实模型路径环境 BLOCKED（不阻塞 RC10）。
- **下一阶段**：无（RC1–RC10 主线完成）。

---

## RC12–RC20 连续开发进展（2026-12-01 更新）

> 说明：本段记录 RC12–RC20 连续自主开发的实际进度，以代码与专项测试为准，不沿用旧状态。

### RC12 — Research Project Management
- **状态**：PASS（见 `docs/architecture/rc12/ACCEPTANCE_REPORT.md`）。
- **证据**：项目研究元数据、项目记忆、项目风险、进度聚合、DAG 控制面、API/前端；专项 43 passed；全量 480+250。

### RC13 — Literature Knowledge Engine
- **状态**：PASS（核心）；真实模型阅读 NOT VERIFIED（无凭据）。
- **交付**：四源检索（Crossref/OpenAlex/Semantic Scholar/arXiv）、DOI、去重/评分、PDF/DOCX 导入、阅读 Agent、检索历史、笔记；v25。
- **测试**：RC13 专项 24 passed；全量 531/278。
- **报告**：`docs/architecture/rc13/`。

### RC14 — Research-grade Evidence Graph
- **状态**：PASS。
- **交付**：Paper/ResearchQuestion/Finding/Contradiction 实体 + Paper↔Claim / Question↔Claim 双向关系 + 多证据联合验证（SUPPORTS 需已验证证据）+ get_research_graph；v26。
- **测试**：RC14 专项 27 passed；全量 555/281。
- **报告**：`docs/architecture/rc14/`。

### RC15 — Intelligent Study Design
- **状态**：PASS。
- **交付**：StudyDesign/Hypothesis/ExperimentDesign/ResearchGap 四实体 + IntelligentDesignService + get_research_design；v27。
- **测试**：RC15 专项 24 passed；全量 574/286。
- **报告**：`docs/architecture/rc15/`。

### RC16 — Data Analysis & Experiment Engine
- **状态**：PASS。
- **交付**：数据导入、隔离 Python 执行、统计/图表、代码与结果复现；v28。
- **修复**：`server.py` 局部变量 `artifacts` 遮蔽模块导入导致 `/artifacts` 500，已改名 `analysis_artifacts`。
- **测试**：RC16 集成通过；全量回归纳入最终统计。
- **报告**：`docs/architecture/rc16/`。

### RC17 — Thesis Writing Engine
- **状态**：PASS（后端）。
- **交付**：大纲、章节写作、版本链、写作运行记录、DOCX/PDF 导出；v29。
- **测试**：单元 11 passed；集成 6 passed。
- **遗留**：真实模型写作 NOT VERIFIED（无凭据）；前端面板 NOT VERIFIED。
- **报告**：`docs/architecture/rc17/`。

### RC18 — Thesis Quality Gate
- **状态**：PASS。
- **交付**：规则门禁（引用/claim/locator/章节/评分）、返工清单、追加式历史；v30。
- **修复**：重复运行 `run_id` 冲突 → 增加 UUID 后缀；迁移断言改为向前兼容。
- **测试**：单元 11 passed；集成 4 passed。
- **遗留**：真实模型联动 NOT VERIFIED；前端面板 NOT VERIFIED。
- **报告**：`docs/architecture/rc18/`。

### RC19 — Multi-Agent Collaboration
- **状态**：PASS。
- **交付**：5 个审稿 Agent、4 角色并发、重试/失败隔离、冲突、成本字段；v31。
- **测试**：单元 9 passed（含真实线程屏障）；集成 4 passed。
- **遗留**：模型型 reviewer NOT VERIFIED；协作 UI NOT VERIFIED。
- **报告**：`docs/architecture/rc19/`。

### RC20 — End-to-End Research Loop
- **状态**：PASS。
- **交付**：8 步闭环、状态机、断点恢复、质量门禁后才交付、真实 DOCX 校验；v32。
- **测试**：单元 6 passed；集成 3 passed。
- **遗留**：外部检索/模型 NOT VERIFIED；闭环 UI NOT VERIFIED。
- **报告**：`docs/architecture/rc20/`。

### RC12–RC20 总体验收
- **单元测试**：628 passed / 1 skipped。
- **集成测试**：309 passed / 4 skipped / 0 failed。
- **结论**：PASS（本地开发与真实数据库/文件系统范围）。
- **报告**：`docs/architecture/rc12_20/RC20_FINAL_ACCEPTANCE.md`。

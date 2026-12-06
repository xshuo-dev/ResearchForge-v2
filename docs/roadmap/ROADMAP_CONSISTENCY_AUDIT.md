# Roadmap Consistency Audit — 路线一致性审计

- **审计日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`，分支 `fix/thesis-workspace-delivery-rc1`
- **审计范围**：RC1–RC10 产品研发主线、P 技术架构专项路线、RC9 范围与既有文档/代码一致性
- **审计方式**：只读审计（未修改任何业务代码，未创建 commit，未执行 reset/clean）
- **结论标记**：PASS / PARTIAL / FAIL / NOT VERIFIED

## 0. 执行前保护确认

| 检查项 | 结果 |
|---|---|
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1`（未切换） |
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| 未创建 commit | 是（本任务全程无 `git commit`） |
| 业务代码 | 未修改（仅新增文档） |
| RC8 验收成果 | 未覆盖、未删除，保持 PASS |
| 工作区未提交修改 | 全部保留（`git status` 的 21 个已跟踪文件修改与全部 untracked 文件原样保留） |

## 1. 已确认的历史阶段（产品主线 RC）

下表结论以**真实验收报告 + 代码证据**为准，非任务书推断。报告文件均已核实存在并读取。

| 阶段 | 名称 | 报告证据 | 代码/数据证据 | 确认状态 |
|---|---|---|---|---|
| RC1 | Conversation Workspace | `RC1_REAL_E2E_ACCEPTANCE_REPORT.md`、`RC1_REAL_E2E_EVIDENCE.md` | `conversations` 表、`conversation.py`、`add_project` | **PASS** |
| RC2 | Provider Gateway / Harness | `RC2_REAL_MODEL_HARNESS_ACCEPTANCE_REPORT.md` | `runtime/harness/*`、`runtime/adapters/` | **PASS** |
| RC3 | 模型接入问题定位 | `RC3_REAL_MODEL_HARNESS_E2E_ACCEPTANCE_REPORT.md`、`docs/audit/DEEPSEEK_*` | 诊断审计文档链 | **PASS** |
| RC4 | DeepSeek 官方 API 真实执行 | `RC4_DEEPSEEK_PROVIDER_REPORT.md` | `runtime/llm_provider` | **PASS** |
| RC5 | DAG Multi-Agent Scheduler | `RC5_DAG_MULTI_AGENT_REPORT.md` | `dag_runs`/`dag_nodes` 表、`dag_scheduler.py` | **PASS** |
| RC5.1 | Harness Reliability | `RC5.1_HARNESS_RELIABILITY_REPORT.md`、`RC5.1_FINAL_AUDIT_REPORT.md` | — | **PARTIAL**（13 项既有测试失败，明确范围外未修） |
| RC6.1 | Evidence Graph | `RC6.1_EVIDENCE_GRAPH_REPORT.md` | `evidence_*` 表、`evidence_graph.py` | **PASS** |
| RC6.2 | Literature Verification | `RC6.2_LITERATURE_VERIFICATION_REPORT.md` | `literature_verify.py`（真实 Crossref/OpenAlex） | **PASS** |
| RC6.3 | PDF Evidence Extraction | `RC6.3_EVIDENCE_EXTRACTION_REPORT.md` | `pdf_extractor.py` | **PASS**（OCR/复杂版面/印刷页码 **PARTIAL**） |
| RC6.4 | Claim Verification | `RC6.4_CLAIM_VERIFICATION_REPORT.md` | `claim_verifier.py`、`claim_verifications` 表 | **PASS**（确定性规则）；**真实模型分析 BLOCKED** |
| RC6.5 | Multi-Agent Peer Review | `RC6.5_MULTI_AGENT_REVIEW_REPORT.md` | `review_engine.py`、`review_*` 表 | **PASS**（确定性）；**真实模型审稿 BLOCKED** |
| RC6.6 | Research Quality Evaluation | `RC6.6_RESEARCH_QUALITY_EVALUATION_REPORT.md` | `quality_evaluator.py`、`quality_*` 表 | **PASS** |
| RC7 | Workflow Automation | `RC7_RESEARCH_WORKFLOW_REPORT.md` | `research_workflow.py`、`workflow_*` 表 | **PASS**（完整润色初稿 **PARTIAL**，需模型） |
| RC8 | Intelligent Paper Revision | `RC8_INTELLIGENT_REVISION_REPORT.md` | `paper_reviser.py`、`revision_*` 表、v18 迁移 | **PASS** |

**一致性结论**：Master Plan 与 Release Tracker 中 RC1–RC8 的状态与真实报告**一致（PASS）**。

## 2. 无法确认 / 需注意的阶段

| 项 | 状态 | 说明 |
|---|---|---|
| **RC9 Research Project Management** | **NOT VERIFIED / 未开始** | 无 RC9 设计文档、无代码、无测试、无验收报告。仅 Master Plan 与 Release Tracker 有占位条目。 |
| **RC10 Productization & Release** | **NOT VERIFIED / 未规划** | 仅在 Master Plan 保留目标与依赖，未展开实现任务（符合本任务「不得擅自规划 RC10」要求）。 |
| **P 技术路线的「完成度」** | **NOT VERIFIED** | P 路线为架构专项方案，文档明确「本次仅交付方案，未执行重构」，全部阶段标 `NOT VERIFIED`。 |
| **DSH 作为最终 Runtime** | **NOT VERIFIED** | DSH 处于 developer preview，P1 可行性探针在审计时标 `NOT VERIFIED`；**不得认定其为最终 Runtime**。 |
| **历史阶段命名差异** | 需注意 | 任务书 RC 名称（如 RC1「Agent IDE」、RC6「Research Quality Control」）与实际报告命名（RC1「Conversation Workspace」、RC6「Research Quality Control 体系」）**存在措辞差异，但阶段顺序与实质一致**，见 §5。 |

## 3. 当前 RC9 状态

**结论：NOT VERIFIED（未开始，已正式定义）。**

- 代码层面：**无任何 RC9 专属模块**。现有 `projects`/`tasks` 表（v2 迁移）与 `add_project`/`list_projects` 等是
  **RC1 对话工作区的底座**，非科研项目管理实现；`thesis_projects`（v3）是**论文工作区**，与研究项目是包含关系，
  二者都不能等同于 RC9。
- 文档层面：**无 RC9 设计文档**。Master Plan 仅一行目标描述，Release Tracker 仅「待开始」。
- 本次审计新增 `docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md`，首次正式定义 RC9 的产品目标、功能边界、
  复用关系、模块划分、开发子阶段、测试策略、验收标准与风险（RC9 的**实现仍为待开发**）。

## 4. P 技术架构专项路线

存在**两份内容不同、编号范围不同**的 P 路线文档，需统一口径（见 §5 差异 D4）：

**路线 A（`docs/architecture/v2/IMPLEMENTATION_ROADMAP.md`）——P1–P8，与本任务书一致：**

| 阶段 | 名称 |
|---|---|
| P1 | DSH 集成探测 + 版本锁定 + 双 Runtime 隔离 |
| P2 | AgentRuntime 接口收敛 |
| P3 | 持久化任务引擎 |
| P4 | Research Domain 工具接入 |
| P5 | Research Orchestrator 和质量门禁 |
| P6 | 模型策略、成本控制和可观测性 |
| P7 | 多 Agent 工作流与用户体验整合 |
| P8 | 端到端测试、性能、安全和发布验收 |

**路线 B（`docs/audit/MIGRATION_ROADMAP.md`）——P0–P7：**

| 阶段 | 名称 |
|---|---|
| P0 | 现状审计和生态调研（本次已完成） |
| P1 | 确定 DSH 集成方式及兼容性 |
| P2 | 模型接入和基础工具整合 |
| P3 | Skills、MCP 和插件整合 |
| P4 | 多 Agent 与工作流整合 |
| P5 | 科研领域能力接入 |
| P6 | 独立 UI 和任务执行链路整合 |
| P7 | 完整论文生成端到端验收 |

**关系认定（PASS）**：
- **RC 是产品研发主线，P 是技术架构专项；两者关联但不互相替代。** 已按此在文档中明确。
- **不得为推进 P 中断 RC9 产品开发**；**DSH 未通过验证前不得认定为最终 Runtime**。两条约束已纳入 RC9 计划与本审计。
- 两份 P 文档为**不同视角的方案**（v2 为分层实现路线，audit 为 DSH 迁移路线），非同一序列的重复，但编号/范围需在文档中显式标注差异，避免协作时混淆。

## 5. 现有代码与路线的差异

| 编号 | 差异项 | 判定 | 说明与处置 |
|---|---|---|---|
| D1 | Master Plan §2 架构图标注「`SCHEMA_VERSION = 15`」 | **FAIL（文档滞后）** | 实际 `runtime/sidecar/store.py` 为 **`SCHEMA_VERSION = 18`**（RC6.1–RC8 已推进至 v18）。需原位修正。 |
| D2 | Master Plan 架构图 Thesis 行未含 RC8 `paper_reviser` | **PARTIAL** | 图中列出 RC6.x–RC7，缺 RC8；RC8 已在「已完成阶段」表登记。需补全架构图。 |
| D3 | Master Plan「未开始」清单仍含「项目管理」 | **PARTIAL** | RC8 已完成并从该句移除，但「项目管理」措辞需与 RC9 正式定义对齐（RC9 已立项）。 |
| D4 | P 路线两份文档编号/名称不一致（A:P1–P8；B:P0–P7） | **PARTIAL（需显式标注）** | 已在此审计与 RC9 计划中显式并列两份定义，避免误认为同一序列；建议后续由项目负责人确认以哪份为主引用。 |
| D5 | 任务书 RC 名称与报告命名措辞差异 | **PARTIAL** | 阶段顺序与实质一致，仅命名措辞不同；已在 §1 以报告实际名称为准记录。 |
| D6 | `projects`/`tasks` 表被误读为「已有项目管理」 | **需澄清（已澄清）** | 这些是 RC1 对话工作区底座，`thesis_projects` 是论文工作区；**均非 RC9 科研项目管理实现**。RC9 须在此基础上增量建设。 |
| D7 | RC9 无任何实现/测试/报告 | **NOT VERIFIED** | 符合「RC9 未开始」预期；本次以计划文档补齐定义，实现待开发。 |

**差异处置**：D1、D2、D3 属文档滞后，本次原位更新 Master Plan；D4–D6 属口径澄清，已在本审计与 RC9 计划中显式标注，无需改代码。

## 6. 需要人工决策的事项

1. **P 路线主引用**：以 `docs/architecture/v2/IMPLEMENTATION_ROADMAP.md`（P1–P8）还是 `docs/audit/MIGRATION_ROADMAP.md`（P0–P7）
   作为正式 P 路线主引用，或明确二者为并行的两类专项（分层实现 vs DSH 迁移）。
2. **RC9 项目级权限深度**：本地单用户 + 项目归属边界（推荐），还是引入多用户 RBAC（工作量与安全要求显著更高）。
3. **里程碑与 RC7 工作流阶段的对齐方式**：独立用户计划，还是直接映射工作流阶段。
4. **文献收藏去重口径**：以已核验 DOI 为主键、标题模糊去重为辅，是否认可。
5. **真实模型 BLOCKED 的处置**：RC6.4/RC6.5/RC7 的模型路径需确认正确端点/凭据后方可解除，当前维持如实标注。

## 7. 后续建议执行顺序

1. **（本任务已完成）** 核对路线一致性，产出本审计与 RC9 计划，原位更新 Master Plan / Release Tracker。
2. **RC9.1** 项目元数据与生命周期（v19 迁移）→ 单测+集成 → 子阶段验收。
3. **RC9.2** 研究计划与里程碑。
4. **RC9.3** 项目知识库与文献收藏（v20）。
5. **RC9.4** 项目进度追踪与研究日志。
6. **RC9.5** 项目级版本、导入导出、多会话恢复（v21）。
7. **RC9.6** 项目级权限与数据隔离边界 + RC9 整体验收报告。
8. **RC9 全部通过后** 再评估 RC10（产品化与发布），且 RC10 需真实部署/安装/升级验证，不得以开发环境成功替代生产验收。

**治理窗口**：主开发窗口负责规划/开发/测试/修复；独立审核窗口负责架构审查、代码审查与验收复核；
GitHub 为统一版本，开发分支隔离任务，Pull Request 为正式合并入口；重大架构调整须先提理由/成本/风险/替代方案，由项目负责人批准。

## 8. 验收要求核对

| 验收项 | 结果 | 依据 |
|---|---|---|
| 主开发路线与实际历史一致 | **PASS** | §1 逐阶段以真实报告+代码核对，RC1–RC8 一致 |
| RC8 保持已验收状态 | **PASS** | 未触碰 RC8 代码与报告，HEAD 不变，v18 保留 |
| RC9 成为唯一当前产品主开发阶段 | **PASS** | Release Tracker 标记 RC9 为当前阶段，RC10 待 RC9 后 |
| P1–P8 技术专项路线独立保留 | **PASS** | §4 显式保留两份 P 路线并标注关系与差异 |
| 不产生未经批准的业务代码修改 | **PASS** | 本次仅新增文档，未改任何业务代码 |
| 不丢失任何现有工作区修改 | **PASS** | 无 reset/clean/删除，未提交修改原样保留 |
| 不改变当前 Git 分支和 HEAD | **PASS** | 分支与 HEAD 均未变（§0） |

**总体结论：路线一致性审计 PASS。** RC1–RC8 历史阶段与文档一致；发现 3 项文档滞后（Master Plan schema 版本与架构图）
已原位修正；P 路线两份定义的差异已显式标注；RC9 已正式立项定义（实现 NOT VERIFIED / 未开始），成为唯一当前产品主开发阶段；
本任务未修改业务代码、未改变分支与 HEAD、未丢失任何现有工作区修改。

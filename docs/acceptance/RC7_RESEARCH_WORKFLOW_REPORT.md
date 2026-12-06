# RC7 — Research Workflow Automation 验收报告

- **阶段**：RC7（端到端科研任务自动化）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1–RC6.6 全部能力
- **设计**：`docs/architecture/RC7_RESEARCH_WORKFLOW_DESIGN.md`

## 0. 工作区保护确认

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1`（未变） |
| 未创建 commit | 是（全程无 `git commit`） |
| RC1–RC6.6 既有工作 | 未修改、未覆盖、未删除 |
| Schema v11–v16 | 保留，本阶段新增 **v17**（纯增量） |
| 动作 | 无 `git reset` / `git clean` / 强制回滚 / 删除文件 |

RC7 未修复 RC5.1 `tests/unit/test_rc5_harness_reliability.py` 的 13 项既有失败（范围外）。

## 1. 修改文件清单

### 新增
- `runtime/thesis/research_workflow.py` — 端到端科研工作流编排器（DAG 规划、依赖、断点恢复、重试、审批、进度、真实执行器）。
- `tests/unit/test_research_workflow.py` — 单元测试（10 项，编排逻辑离线）。
- `tests/integration/test_research_workflow_integration.py` — 集成测试（6 项，真实执行器 + 真实库）。
- `docs/architecture/RC7_RESEARCH_WORKFLOW_DESIGN.md` — 设计文档。
- `docs/acceptance/RC7_RESEARCH_WORKFLOW_REPORT.md` — 本报告。

### 修改
- `runtime/sidecar/store.py` — 新增 **v17 迁移**（`workflow_runs` / `workflow_steps` / `workflow_approvals` 三表，纯增量）；`SCHEMA_VERSION = 17`。

## 2. 工作流设计

端到端科研流水线（10 阶段，线性 DAG，显式依赖）：

```
plan → literature → verify → pdf → evidence → methodology
     → claim_verify → review → (approval) → quality → draft
```

每个阶段是**真实执行器**，非静态占位：
- **确定性阶段**：`plan`（结构化计划）、`pdf`（RC6.3 真实 PDF 解析+证据入图）、`evidence`（RC6.1 图）、`methodology`（从 claim 推导）、`claim_verify`（RC6.4）、`review`（RC6.5）、`quality`（RC6.6）、`draft`（从已验证 claim+证据组装）。
- **真实外部 API 阶段**：`literature`（真实 Crossref 检索）、`verify`（RC6.2 真实注册机构核验）。

**编排职责**：DAG 依赖校验、按序执行、断点恢复（已完成阶段不重跑）、失败重试（指数退避，超过次数标记 failed）、用户审批门（review 后、draft 前）、进度查询、产物落盘。

## 3. 真实数据库证据

来源：`.work/_rc7_db_evidence.py`（真实 PDF + 真实 SQLite；literature/verify 为网络阶段，此处用 stub，真实 Crossref 单独测试）。

```
SCHEMA_VERSION 17 store 17 integrity ['ok']
```

**启动后**（运行至审批门）：state=`waiting_approval`，current=`review`，plan→review 全部 `completed`，quality/draft `pending`。

**审批后**（approve）：state=`completed`，10 阶段全部 `completed`。

**`workflow_runs` 原始行**：
```
('wf_110b11048829', 'proj', 'Catalyst reaction rates', 'completed', '', '2026-11-26T17:01:50+08:00', '2026-11-26T17:01:51+08:00')
```
**`workflow_steps` 原始行**（stage, state, attempts, output_path）：
```
('plan', 'completed', 1, '...\plan\research_plan.json')
('pdf', 'completed', 1, '...\pdf\pdf.json')
('evidence', 'completed', 1, '...\evidence\evidence.json')
('claim_verify', 'completed', 1, '...\claim_verify\claim_verification.json')
('review', 'completed', 1, '...\review\review.json')
('quality', 'completed', 1, '...\quality\quality.json')
('draft', 'completed', 1, '...\draft\draft.md')
...
```
**`workflow_approvals` 原始行**：`('review', 'approve', 'tester')`

**draft 真实产物**：
```json
{"topic": "Catalyst reaction rates",
 "note": "Deterministic assembly from verified claims and evidence. Full prose generation requires a model (environment-blocked).",
 "sections": [...]}
```

> 说明：draft 从**已验证的 claim + 证据**组装。流水线自身在 pdf 阶段提取证据但不自动创建 claim，因此该次运行的 sections 为空（如实，未伪造）；集成测试 `test_draft_stage_assembles_from_real_claims` 验证了当图中存在带证据的 claim 时，draft 真实组装出内容。完整润色初稿需真实模型（环境 BLOCKED），draft 的 note 已如实标注。

## 4. 测试结果

### RC7 专项
命令：`.venv\Scripts\python.exe -m pytest tests/unit/test_research_workflow.py tests/integration/test_research_workflow_integration.py -q -p no:cacheprovider -p no:tmpdir`

```
16 passed
```
- **单元（10）**：运行至审批门、审批完成、拒绝停止、失败停止+重试次数、断点恢复不重跑、plan 真实产物、空主题拒绝、非等待审批报错、非法决策报错、历史记录。
- **集成（6，真实执行器 + 真实库）**：确定性全链路真实执行、真实 PDF 阶段提取证据入图、draft 从真实 claim 组装、**真实 Crossref 检索**（realnetwork）、v17 Schema 与完整性、审批落库。

### 真实外部 API
`test_real_literature_stage_hits_crossref`（`@pytest.mark.realnetwork`）本次**真实调用 Crossref 成功**（检索 "protein folding"）。该测试在网络不可达时明确 `skip`，不伪造。

### 回归
命令：RC6.1–RC6.6 全部测试（evidence_graph、pdf、claim_verifier、review_engine、quality_evaluator 单元+集成）

```
154 passed
```
命令：`tests/unit/test_store.py tests/unit/test_literature_verify.py tests/integration/test_literature_verification_integration.py tests/unit/test_thesis_core.py`

```
54 passed
```
（RC7 仅新增 v17 纯增量迁移，未改动 RC1–RC6.6 逻辑。）

## 5. 真实模型 / 真实外部 API

- **真实外部 API（Crossref）：PASS**，文献检索阶段真实调用成功，单独报告。
- **真实模型：BLOCKED**（与 RC6.4/RC6.5 一致，环境凭据/端点不匹配）。`draft` 阶段完整润色初稿需模型，当前为**确定性组装**并如实标注，未伪造完整初稿。
- **离线确定性流水线：PASS**，除两个网络阶段外全部离线真实执行。

## 6. 失败场景测试

- 阶段失败 → 停止流水线，下游 `pending`，该阶段 `failed`，重试 2 次后定案（`test_failed_stage_stops_and_marks_failed`）。
- 空主题 → `WorkflowError`。
- 非等待审批状态审批 → `WorkflowError`。
- 非法审批决策 → `WorkflowError`。
- 网络阶段不可达 → 阶段真实失败或测试 `skip`，不伪造。

开发中修复的缺陷（均已修复并测试，无遗留）：
- 阶段排序误用字符串比较导致字母序靠前的阶段被跳过 → 改为 `STAGE_ORDER` 位置排序。
- 审批后未运行 quality 阶段 → 审批后从 gate 的下一阶段开始执行。
- `draft` 执行器在证据无 source 时 `IndexError` → 修正空列表处理。

## 7. PASS / PARTIAL / BLOCKED 验收矩阵

| 验收项 | 结果 | 依据 |
|---|---|---|
| DAG 自动规划 + 任务依赖 | PASS | 10 阶段显式依赖，无环校验 |
| 断点恢复 | PASS | `resume` 不重跑已完成阶段 |
| 任务进度 | PASS | `get_progress` 真实状态 |
| Agent/阶段失败恢复 | PASS | 重试 + 失败停止，不伪造成功 |
| 用户审批 | PASS | review 后审批门，审批落库 |
| 项目文件管理 | PASS | 每阶段产物真实落盘 |
| 真实执行状态 | PASS | 每阶段真实执行并持久化 |
| 真实 PDF 解析→证据图 | PASS | 集成测试真实入图 |
| 真实 Crossref 检索 | PASS | realnetwork 测试真实调用成功 |
| 论文初稿 | PARTIAL | 确定性组装真实产出；完整润色需模型（BLOCKED） |
| 不将静态流程冒充自动化 | PASS | 每阶段真实执行器，状态真实持久化 |
| 单元测试 | PASS | 10 passed |
| 集成测试（真实执行器 + 真实库） | PASS | 6 passed |
| 回归测试 | PASS | 154 + 54 passed |
| 未修改 RC1–RC6.6 既有工作 | PASS | v11–v16 保留，HEAD 不变 |

**总体结论：端到端科研工作流自动化 PASS（确定性阶段 + 真实外部 API 全部真实执行；完整润色初稿 PARTIAL，需模型）。**

## 8. 范围边界

- 未改动 Provider Gateway / DeepSeek 配置；完整润色初稿的模型路径环境 BLOCKED，未伪造。
- 未开发 RC8 及后续；未修复 RC5.1 既有 13 项测试失败。
- 未创建任何 Git commit；RC1–RC6.6 既有工作全部保留。

**本阶段完成，进入 RC8。**

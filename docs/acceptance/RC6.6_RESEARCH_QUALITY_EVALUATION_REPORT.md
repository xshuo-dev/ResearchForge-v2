# RC6.6 — Research Quality Evaluation 验收报告

- **阶段**：RC6.6（论文质量评价引擎）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph、RC6.2 Literature Verification、RC6.3 PDF Extraction、RC6.4 Claim Verification、RC6.5 Multi-Agent Review
- **设计**：`docs/architecture/RC6.6_RESEARCH_QUALITY_EVALUATION_DESIGN.md`

## 0. 工作区保护确认

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1`（未变） |
| 未创建 commit | 是（全程无 `git commit`） |
| RC1–RC6.5 既有工作 | 未修改、未覆盖、未删除 |
| Schema v11–v15 | 保留，本阶段新增 **v16**（纯增量） |
| 动作 | 无 `git reset` / `git clean` / 强制回滚 / 删除文件 |

RC6.6 未修复 RC5.1 `tests/unit/test_rc5_harness_reliability.py` 的 13 项既有失败（范围外）。

## 1. 修改文件清单

### 新增
- `runtime/thesis/quality_evaluator.py` — 论文质量评价引擎（10 维度、确定性规则、证据引用、风险等级、需评估标记、改进建议）。
- `tests/unit/test_quality_evaluator.py` — 单元测试（11 项，离线确定性）。
- `tests/integration/test_quality_evaluation_integration.py` — 集成测试（10 项，真实 PDF 证据 + 全链路真实库）。
- `docs/architecture/RC6.6_RESEARCH_QUALITY_EVALUATION_DESIGN.md` — 设计文档。
- `docs/acceptance/RC6.6_RESEARCH_QUALITY_EVALUATION_REPORT.md` — 本报告。

### 修改
- `runtime/sidecar/store.py` — 新增 **v16 迁移**（`quality_runs` / `quality_scores` 两表，纯增量）；`SCHEMA_VERSION = 16`。

## 2. 评价维度与评分规则

10 个维度，能从证据图客观计算的用**确定性规则**打分，每个分数带 `basis`（规则依据）与 `evidenceRefs`（真实 claim/source ID）：

| 维度 | 规则 |
|---|---|
| 文献质量 | `100 × 已核验 DOI 来源数 / 有 DOI 的来源数`；无 DOI 来源则需评估 |
| 引用完整性 | `100 × 有引用的 claim 数 / 总 claim 数` |
| 证据覆盖率 | `100 × 有证据的 claim 数 / 总 claim 数` |
| Claim 支持率 | `100 × SUPPORTS claim 数 / 有判定的 claim 数` |
| 研究方法合理性 | 基础 100，每个 method 审稿 major/critical finding 扣 20 |
| 数据与结论一致性 | 基础 100，每个 data 审稿 critical finding 扣 30 |
| 论证逻辑 | `0.6 × 证据覆盖率 + 0.4 × Claim 支持率` |
| 学术规范 | `引用完整性 与 文献质量 的可计算部分均值` |
| 研究创新性 | **REQUIRES_ASSESSMENT**（需读正文，不伪造） |
| 研究局限性披露 | **REQUIRES_ASSESSMENT**（需读正文，不伪造） |

**核心约束**：总分是**可计算维度的聚合分**，明确标注；需评估维度**绝不**计入总分，也不编造分数。**未用模型生成总分冒充科学评价**。

## 3. 持久化（v16 迁移，纯增量）

- `quality_runs`：一次评价运行（run_id, project_id, paper_ref, overall_risk, computable_score, dimension_count, created_at）。
- `quality_scores`：每维度一行（score_id, run_id, dimension, score, max_score, basis, evidence_refs(JSON), risk, note）。

历史追加，不覆盖。

## 4. 真实数据库证据

来源：`.work/_rc66_db_evidence.py`（真实 PDF + RC6.3→RC6.4→RC6.5 全链路 + 真实 SQLite）。

```
SCHEMA_VERSION 16 store 16 integrity ['ok']
runId qlt_5818726d3d91 overallRisk low computableScore 82.857
requiresAssessment ['limitation_disclosure', 'literature_quality', 'research_novelty']
```

| 维度 | score | risk | 依据（basis） |
|---|---|---|---|
| 证据覆盖率 | 100.0 | low | 2/2 claims have evidence |
| 引用完整性 | 50.0 | medium | 1/2 claims have a citation |
| Claim 支持率 | 100.0 | low | 1/1 judged claims are SUPPORTS |
| 研究方法合理性 | 80.0 | low | 1 major/critical methodology findings |
| 数据与结论一致性 | 100.0 | low | 0 critical data inconsistencies |
| 论证逻辑 | 100.0 | low | 0.6 x coverage + 0.4 x support |
| 学术规范 | 50.0 | medium | avg(citation, literature) |
| 文献质量 | None | unknown | no DOI-bearing sources（需评估） |
| 研究创新性 | None | unknown | REQUIRES_ASSESSMENT |
| 研究局限性披露 | None | unknown | REQUIRES_ASSESSMENT |

**`quality_runs` 原始行**：
```
('qlt_5818726d3d91', 'proj', 'paper.md', 'low', 82.857, 10, '2026-11-26T16:35:42+08:00')
```
**`quality_scores` 原始行**（每条可计算分数均带 basis + 真实 evidence_refs）：
```
('evidence_coverage', 100.0, 100.0, '2/2 claims have evidence', '["clm_d85bbeccb2b3","clm_e87f6aebb320"]', 'low', '')
('citation_completeness', 50.0, 100.0, '1/2 claims have a citation', '["clm_e87f6aebb320"]', 'medium', '')
('method_reasonableness', 80.0, 100.0, '1 major/critical methodology findings', '["clm_d85bbeccb2b3"]', 'low', '')
('research_novelty', None, 100.0, 'novelty requires reading the paper prose...', '[]', 'unknown', 'REQUIRES_ASSESSMENT')
...
```

## 5. 测试结果

### RC6.6 专项
命令：`.venv\Scripts\python.exe -m pytest tests/unit/test_quality_evaluator.py tests/integration/test_quality_evaluation_integration.py -q -p no:cacheprovider -p no:tmpdir`

```
21 passed
```
- **单元（11）**：空项目需评估、可计算维度带依据打分、文献质量随 DOI 核验、引用完整性、Claim 支持率需验证、方法/数据扣分、论证逻辑与学术规范、聚合分排除需评估、历史追加、未知运行报错、建议生成。
- **集成（10，真实 PDF + 全链路真实库）**：10 维度齐全、覆盖率/引用、文献质量、Claim 支持率、正文维度不打分、证据引用绑定真实实体、聚合分排除需评估、历史追加、v16 Schema 与完整性、建议存在。

### 回归
命令：RC6.1–RC6.5 全部测试（evidence_graph、pdf、claim_verifier、review_engine 单元+集成）

```
138 passed
```
命令：`tests/unit/test_store.py tests/unit/test_literature_verify.py tests/integration/test_literature_verification_integration.py tests/unit/test_thesis_core.py`

```
54 passed
```
（含 RC6.2 真实 API 测试，本次通过。RC6.6 仅新增 v16 纯增量迁移，未改动 RC1–RC6.5 逻辑。）

## 6. 真实模型 / 真实外部 API

- **本阶段不引入任何模型调用。** 质量评分完全由确定性规则 + 证据图数据计算，符合"不得使用模型随意生成一个总分冒充科学评价"。
- **真实外部 API**：RC6.6 不调用外部 API；回归中的 RC6.2 Crossref 真实测试通过。
- **离线确定性评分：PASS**，不依赖网络。

## 7. 失败场景测试

- 空项目 → 可计算维度标记需评估，不编造分数。
- 无 DOI 来源 → 文献质量需评估。
- 无 Claim 验证记录 → Claim 支持率需评估（建议先跑 RC6.4）。
- 未知评价运行 → `QualityEvaluationError`。
- 方法/数据审稿发现 → 按严重度扣分。

开发中修正：集成测试对 PDF 源（无 DOI）文献质量的预期从 100 修正为需评估——这是引擎对真实数据的诚实行为，非缺陷。

## 8. PASS / PARTIAL / BLOCKED 验收矩阵

| 验收项 | 结果 | 依据 |
|---|---|---|
| 评价引擎（QualityEvaluator） | PASS | 10 维度输出 |
| 文献质量/引用完整性/证据覆盖率/Claim 支持率 | PASS | 确定性规则，真实依据 |
| 研究方法合理性/数据与结论一致性 | PASS | 基于 RC6.5 审稿发现扣分 |
| 论证逻辑/学术规范 | PASS | 可计算维度加权 |
| 评分有明确规则和依据 | PASS | 每分数带 basis |
| 评分绑定证据引用 | PASS | evidenceRefs 真实 claim/source ID |
| 研究创新性/局限性披露不伪造 | PASS | REQUIRES_ASSESSMENT，不打分 |
| 不用模型随意生成总分 | PASS | 无模型调用，可计算维度聚合 |
| 风险等级 | PASS | high/medium/low/unknown |
| 需人工确认的问题 | PASS | requiresAssessment + 建议 |
| 改进建议 | PASS | 基于低分与需评估维度 |
| 结果持久化（v16） | PASS | 真实行导出 |
| 历史记录可追溯、不覆盖 | PASS | 追加式 |
| 单元测试 | PASS | 11 passed |
| 集成测试（真实 PDF + 全链路真实库） | PASS | 10 passed |
| 回归测试 | PASS | 138 + 54 passed |
| 未修改 RC1–RC6.5 既有工作 | PASS | v11–v15 保留，HEAD 不变 |

**总体结论：论文质量评价引擎 PASS（确定性、规则驱动、证据溯源、需评估维度如实标记，未伪造总分）。**

## 9. 范围边界

- 未引入模型调用；评分完全规则 + 证据驱动。
- 未开发 RC7 及后续；未修复 RC5.1 既有 13 项测试失败。
- 未创建任何 Git commit；RC1–RC6.5 既有工作全部保留。

**本阶段完成，进入 RC7。**

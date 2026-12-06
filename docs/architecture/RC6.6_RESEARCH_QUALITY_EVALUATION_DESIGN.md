# RC6.6 — Research Quality Evaluation 设计文档

- **阶段**：RC6.6（论文质量评价引擎）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph、RC6.2 Literature Verification、RC6.3 PDF Extraction、RC6.4 Claim Verification、RC6.5 Multi-Agent Review

## 0. 工作区保护

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变） |
| 分支 | `fix/thesis-workspace-delivery-rc1`（未变） |
| v11–v15 迁移 | 保留，本阶段新增 v16（纯增量） |
| 动作 | 无 reset/clean/强制回滚；未创建 commit |

## 1. P1 审计（评分输入来源）

质量评分必须**有明确规则和依据**，因此从真实图数据计算，而非模型随意生成。可用输入：

| 评价维度 | 数据来源 | 计算方式 |
|---|---|---|
| 文献质量 | `evidence_sources.doi_verification` | 已核验 DOI 来源占比 |
| 引用完整性 | `evidence_citations` | 有引用的 claim 占比 |
| 证据覆盖率 | `evidence_claim_evidence` | 有证据的 claim 占比 |
| Claim 支持率 | `claim_verifications`（RC6.4） | 判定为 SUPPORTS 的 claim 占比 |
| 研究方法合理性 | `review_findings`（methodology-reviewer） | 强断言未建立的扣分 |
| 数据与结论一致性 | `review_findings`（data-reviewer） | 数值冲突扣分 |
| 论证逻辑 | 证据覆盖率 + Claim 支持率 | 综合 |
| 研究创新性 | 无法从证据图客观判定 | **标记需评估，不伪造** |
| 学术规范 | 引用完整性 + 文献质量 | 综合 |
| 研究局限性披露 | 需论文正文文本 | **标记需评估，不伪造** |

**原则**：能客观计算的维度用确定性规则打分；无法客观判定的维度（创新性、局限性披露）显式标记 `REQUIRES_ASSESSMENT`，列入"需人工确认的问题"，**绝不编造分数或总分**。

## 2. 评分模型

- 分数为 **0–100**，每维度给出：`score`、`maxScore=100`、`basis`（规则依据）、`evidenceRefs`（证据引用，真实 claim/source/evidence ID）、`risk`。
- **风险等级**：`high`（<50）、`medium`（50–74）、`low`（≥75）、`unknown`（需评估）。
- **总分**：仅对可计算维度聚合，明确标注为"可计算维度聚合分"，**不与需评估维度混合**，不冒充全维度科学评价。

### 规则细则

- **文献质量**：`100 × 已核验来源数 / 有 DOI 的来源数`；无来源则 `unknown`。
- **引用完整性**：`100 × 有引用的 claim 数 / 总 claim 数`；无 claim 则 `unknown`。
- **证据覆盖率**：`100 × 有证据的 claim 数 / 总 claim 数`。
- **Claim 支持率**：`100 × SUPPORTS claim 数 / 有判定的 claim 数`；无判定则 `unknown`。
- **研究方法合理性**：基础 100，每个 method 审稿 major 级 finding 扣 20（下限 0）。
- **数据与结论一致性**：基础 100，每个 data 审稿 critical finding 扣 30（下限 0）。
- **论证逻辑**：`证据覆盖率 × 0.6 + Claim 支持率 × 0.4`（若两者皆 unknown 则 unknown）。
- **学术规范**：`引用完整性 × 0.5 + 文献质量 × 0.5`（若任一 unknown，仅取可计算部分并标注）。
- **研究创新性** / **研究局限性披露**：`REQUIRES_ASSESSMENT`，不打分。

## 3. 工作流

```
evaluate(project_id, paper_ref)
  → 收集图输入（claims / citations / sources / claim_verifications / review_findings）
  → 逐维度确定性评分（能算则算，不能算则标记需评估）
  → 计算可计算维度聚合分 + 风险等级
  → 生成改进建议（基于低分维度）
  → 持久化 quality_runs + quality_scores（追加式，不覆盖）
  → 返回维度评分、依据、证据引用、风险、需人工确认项、改进建议
```

## 4. 持久化（v16 迁移，纯增量）

- `quality_runs`：评价运行（run_id, project_id, paper_ref, overall_risk, computable_score, dimension_count, created_at）。
- `quality_scores`：每维度评分（score_id, run_id, project_id, dimension, score, max_score, basis, evidence_refs, risk, note, created_at）。

历史追加，不覆盖；`evidence_refs` 存真实 ID 的 JSON 列表。

## 5. 验收要点

- 评分有明确规则和依据，每维度绑定真实证据引用。
- 能客观判定的维度打分，不能的标记需评估，**不伪造总分**。
- 集成测试用真实 PDF 证据 + 真实库验证评分链路。

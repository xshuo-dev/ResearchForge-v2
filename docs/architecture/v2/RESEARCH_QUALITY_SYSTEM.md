# RESEARCH QUALITY SYSTEM — 科研质量体系设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`RESEARCH_ORCHESTRATOR.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标

在 L4（科研领域层）建立**五层质量体系**，对科研产出做**可复现、证据绑定**的质量判定。

**核心原则**：**确定性优先，模型辅助；禁止纯模型主观评分**。能从证据图计算的维度**必须确定性计算**，
无法从结构化数据判定的维度**显式标注**，**绝不伪造分数**。

## 2. 现状基线（代码证据）

| 能力 | 现有实现 | 证据 |
| --- | --- | --- |
| 质量评价引擎 | `QualityEvaluator`：十维、证据绑定、**确定性、无模型调用**；聚合分仅覆盖可计算维度 | `runtime/thesis/quality_evaluator.py` |
| 十个维度 | `LITERATURE_QUALITY / CITATION_COMPLETENESS / EVIDENCE_COVERAGE / CLAIM_SUPPORT_RATE / METHOD_REASONABLENESS / DATA_CONSISTENCY / ARGUMENT_LOGIC / SCHOLARLY_STANDARDS / RESEARCH_NOVELTY / LIMITATION_DISCLOSURE` | `runtime/thesis/quality_evaluator.py:23-32` |
| 需人工/模型评估维度 | `RESEARCH_NOVELTY`、`LIMITATION_DISCLOSURE` → `REQUIRES_ASSESSMENT`（`score=None`） | `runtime/thesis/quality_evaluator.py:35,349,354` |
| 维度评分结构 | `DimensionScore(dimension, score, max_score, basis, evidence_refs, risk, note)` | `runtime/thesis/quality_evaluator.py:84` |
| 风险分档 | `HIGH/MEDIUM/LOW/UNKNOWN`（`<50 high`，`<75 medium`，否则 low） | `runtime/thesis/quality_evaluator.py:41-52` |
| 论点核验 | `ClaimVerifier` + 证据图，**规则默认**，可选 `ModelClaimAnalyzer`（opt-in，记录模型名，失败即报错） | `runtime/thesis/claim_verifier.py:13,429` |
| 证据图 | `EvidenceGraphService`：claims/sources/segments/locators/citations/verifications | `runtime/thesis/evidence_graph.py` |
| 文献核验 | `literature_verify.py`（DOI/文献真实性） | `runtime/thesis/literature_verify.py` |
| 多 Agent 评审 | `ReviewEngine`（确定性；模型规划路径**显式 BLOCKED，不伪造**） | `runtime/thesis/review_engine.py:18-20` |
| 质量落库 | `quality_runs` / `quality_scores`（dimension/score/max_score/basis/evidence_refs/risk/note） | `runtime/sidecar/store.py` |
| 引用核验 | `claim_verifications`、`evidence_*`、`review_runs/findings/conflicts` 表 | `runtime/sidecar/store.py` |

**判定**：质量体系的**引擎与数据基础已完整存在**。本设计是**分层组织与能力补全**，不重建评分逻辑。

## 3. 五层质量模型

将现有十个维度归入五层，形成**分层质量门禁**：

| 层 | 名称 | 覆盖维度 | 判定方式 |
| --- | --- | --- | --- |
| **L1** | 文献真实性 | `LITERATURE_QUALITY`、`CITATION_COMPLETENESS` | 确定性（文献核验 + 引用完整性） |
| **L2** | 证据一致性 | `EVIDENCE_COVERAGE`、`CLAIM_SUPPORT_RATE`、`DATA_CONSISTENCY` | 确定性（证据图） |
| **L3** | 论证完整性 | `ARGUMENT_LOGIC` | 确定性（论点-证据结构） |
| **L4** | 方法学质量 | `METHOD_REASONABLENESS` | 确定性（方法学规则） |
| **L5** | 论文规范 | `SCHOLARLY_STANDARDS`、`RESEARCH_NOVELTY`、`LIMITATION_DISCLOSURE` | 规范确定性；新颖性/局限性 `REQUIRES_ASSESSMENT` |

**分层门禁**：论文交付前逐层过门，**任一基础层（L1–L4）未达标即阻断**，不进入上层。
L5 中需人工评估的维度**不阻断**，但**必须显式标注**，不得用模型分数填充。

## 4. 确定性 vs 模型评估（关键约束）

| 类型 | 规则 | 落点 |
| --- | --- | --- |
| **确定性评估** | 可从证据图/文献元数据计算，**必须**用确定性逻辑，结果可复现 | `QualityEvaluator` 现有 8 维 |
| **需评估（REQUIRES_ASSESSMENT）** | 依赖阅读正文语义，**不得**由模型直接给分，**显式标注**待人工 | `RESEARCH_NOVELTY`、`LIMITATION_DISCLOSURE` |
| **模型辅助（可选、显式）** | 仅在用户显式开启时，经 `ModelClaimAnalyzer` 类组件调用，**记录模型名与来源**，失败即报错，**不静默降级** | `claim_verifier.py` 现有 opt-in 模型分析器 |

**禁止项**：**禁止纯模型主观评分**。任何模型参与的评分必须**可追溯、可标注、可拒绝**，
且**不得与确定性分数混同**（`DimensionScore.source` 区分 `rule` / `model`）。

## 5. 质量数据流

```text
文献检索 → 证据图(claims/sources/segments/locators)
        → ClaimVerifier(论点核验，规则默认)
        → 多Agent评审(ReviewEngine，确定性)
        → QualityEvaluator(十维评分)
        → 分层门禁(L1→L5)
        → 质量报告(quality_runs/quality_scores)
        → 阻断/放行 → 论文交付
```

- 每层评分**落库**（`quality_scores`，append-only），保留历史，**不覆盖**既有评测。
- 报告标注**维度来源**（`rule`/`model`）与**证据引用**（`evidence_refs`），**无证据的分数不展示**。

## 6. 与编排/模型网关的边界

- 质量体系是**编排器的质量门禁**，编排器在阶段间调用，**不直接驱动模型评分**。
- 若启用模型辅助评估，经 **Model Gateway** 统一调用，**受限额与追踪约束**，不绕过网关。
- 质量门禁**只判定与阻断**，**不改写**科研产物（写作产物由 Writing Agent 负责）。

## 7. 能力补全（新增，非重建）

| 补全项 | 说明 | 复用基础 |
| --- | --- | --- |
| 分层门禁编排 | 将十维归入五层，按层设阈值与阻断策略 | 复用 `QualityEvaluator` 维度 |
| 来源标注 | 每维标注 `rule`/`model`，报告区分 | 复用 `DimensionScore` |
| 门禁集成 | 与 `research_workflow.py` 审批门对齐，交付前强制过门 | 复用 `workflow_approvals` |
| 人工评估界面 | 对 `REQUIRES_ASSESSMENT` 维度提供人工录入，不自动填充 | 复用 `quality_scores` |

## 8. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 确定性复现测试 | 同输入同输出 | 多次评测结果一致 |
| 分层门禁测试 | L1–L4 未达标阻断 | 阻断生效，不进入上层 |
| 评估标注测试 | 新颖性/局限性不自动打分 | 标 `REQUIRES_ASSESSMENT` |
| 模型辅助测试 | opt-in 模型分析 | 记录来源，失败报错，不静默 |
| 证据绑定测试 | 分数均有 `evidence_refs` | 无证据分数不展示 |
| 历史不可篡改测试 | append-only 落库 | 历史评测不覆盖 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 9. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 模型评分混入确定性分 | 结果不可复现 | 强制来源标注，禁止混同 |
| REQUIRES_ASSESSMENT 被自动填充 | 伪造分数 | 显式标注，不自动打分 |
| 门禁阈值不当 | 误阻断/漏放 | 阈值可配置，先观察后收紧 |
| 历史被覆盖 | 无法追溯 | append-only，不改写历史 |

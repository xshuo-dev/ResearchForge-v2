# RC15 架构设计（ARCHITECTURE）

## 阶段目标

RC15 智能研究设计：把项目的研究意图结构化为可持久化的实体——StudyDesign（研究方案）、Hypothesis（假设）、ExperimentDesign（实验设计）、ResearchGap（研究空白），并支持与既有 Claim/Evidence 体系的关联。

## 新增实体

### StudyDesign
研究方案：design_id/title/kind(observational/experimental/...)/question_ids/variables(IV/DV/协变量)/sample_size/inclusion_criteria/exclusion_criteria。

### Hypothesis
研究假设：hypothesis_id/statement/direction(positive/negative/none)/type(research_hypothesis/null_hypothesis)/status(proposed/supported/refuted/inconclusive)/confidence/supporting_evidence(claim_id 列表)/design_id。

### ExperimentDesign
实验设计：experiment_id/hypothesis_id/design_type(rct/quasi/observational)/treatment_groups/control_group/outcome_measures/randomization/blinding/power/protocol。

### ResearchGap
研究空白：gap_id/domain/description/evidence_covered/evidence_missing/severity(high/medium/low)/status(open/closed)。

## 模块划分

- `runtime/sidecar/store.py`：v27 迁移 + Store 底层 CRUD（4 实体）。
- `runtime/thesis/study_design.py`：`IntelligentDesignService` 业务层（校验、ID 生成、关联、全量视图）。

## 数据流

1. 用户创建 StudyDesign，绑定研究问题（question_ids）。
2. 在 Design 下创建 Hypothesis，记录方向/类型/状态。
3. 为 Hypothesis 创建 ExperimentDesign，记录实验操作细节。
4. 记录 ResearchGap，标注已被证据覆盖/缺失的部分。
5. `get_research_design(project_id)` 聚合返回完整研究设计视图。

## 约束

- 标题/陈述/描述为空时拒绝创建。
- Hypothesis status 只能取 proposed/supported/refuted/inconclusive。
- supporting_evidence 记录真实 claim_id，重复链接幂等。
- 所有实体 project_id 隔离。
- 不调用 LLM，不编造研究方案或假设。

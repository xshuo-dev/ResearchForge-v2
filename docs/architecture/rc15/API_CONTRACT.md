# RC15 API 契约（API_CONTRACT）

## 数据模型

- **StudyDesign**: design_id/project_id/title/kind/question_ids/variables/sample_size/inclusion_criteria/exclusion_criteria/created_at
- **Hypothesis**: hypothesis_id/project_id/design_id/statement/direction/type/status/confidence/supporting_evidence/created_at
- **ExperimentDesign**: experiment_id/project_id/hypothesis_id/design_type/treatment_groups/control_group/outcome_measures/randomization/blinding/power/protocol/created_at
- **ResearchGap**: gap_id/project_id/domain/description/evidence_covered/evidence_missing/severity/status/created_at

## IntelligentDesignService 方法

| 方法 | 说明 |
| --- | --- |
| create_study_design(project_id, title, *, kind, question_ids, variables, sample_size, inclusion_criteria, exclusion_criteria, created_by) | 创建研究方案 |
| get_study_design / list_study_designs | 查询方案 |
| link_question_to_design(project_id, design_id, claim_id) | 关联研究问题 |
| create_hypothesis(project_id, statement, *, direction, type, status, confidence, design_id, supporting_evidence, created_by) | 创建假设 |
| get_hypothesis / list_hypotheses(project_id, design_id?) | 查询假设 |
| link_claim_to_hypothesis(project_id, hypothesis_id, claim_id) | 关联证据/论点（幂等） |
| update_hypothesis_status(project_id, hypothesis_id, status) | 更新状态（白名单校验） |
| create_experiment_design(project_id, *, hypothesis_id, design_type, treatment_groups, control_group, outcome_measures, randomization, blinding, power, protocol, created_by) | 创建实验设计 |
| get_experiment_design / list_experiment_designs(project_id, hypothesis_id?) | 查询实验设计 |
| create_research_gap(project_id, *, domain, description, evidence_covered, evidence_missing, severity, status, created_by) | 记录研究空白 |
| get_research_gap / list_research_gaps(project_id, severity?, status?) | 查询研究空白 |
| get_research_design(project_id) | 返回完整研究设计视图（含 counts） |

## 错误类型

- StudyDesignError: 参数非法（空标题/空陈述/空描述/非法 status）
- NotFoundError: 实体不存在

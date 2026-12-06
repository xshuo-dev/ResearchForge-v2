# RC15 安全审计（SECURITY_AUDIT）

## 数据隔离
- 4 张新表主键均含 project_id，跨项目不可见。
- list_hypotheses / list_experiment_designs / list_research_gaps 均按 project_id 过滤。

## 输入校验
- StudyDesign 标题为空拒绝。
- Hypothesis 陈述为空拒绝；status 仅允许 proposed/supported/refuted/inconclusive。
- ResearchGap 描述为空拒绝。
- link_claim_to_hypothesis 重复链接幂等，不会重复记录。

## 不伪造保证
- 研究方案、假设、实验设计、研究空白均由调用者声明，服务层不调用 LLM、不编造内容。
- confidence 与 status 分开存储，不互相替代。

## 审计结论

| 项目 | 结论 |
| --- | --- |
| 数据隔离 | PASS |
| 输入校验 | PASS |
| 不伪造保证 | PASS |

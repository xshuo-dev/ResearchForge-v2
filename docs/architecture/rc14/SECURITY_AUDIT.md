# RC14 安全审计（SECURITY_AUDIT）

## 1. 数据隔离
- 所有新表主键含 project_id，跨项目不可见
- paper_claims/question_claims 以 project_id 为主键一部分，不会泄漏跨项目关系
- 反向查询通过 SQL JOIN + WHERE project_id 过滤，无全局扫描

## 2. 输入校验
- record_aggregate_claim_verdict: result 必须 ∈ CLAIM_VERDICTS
- SUPPORTS 结果拒绝引用未验证的证据（VerificationError）
- Contradiction finding_a ≠ finding_b（自矛盾被拒绝）
- 双向关系先校验端点存在再创建链接

## 3. 不伪造保证
- 所有实体 ID、内容来自调用者传入，图层不编造
- aggregate_verdict 仅记录 rule/model versioned 的历史结果
- confidence 与 verification_status 分开存储

## 4. 审计结论

| 项目 | 结论 |
| --- | --- |
| 数据隔离 | PASS |
| 输入校验 | PASS |
| 不伪造保证 | PASS |

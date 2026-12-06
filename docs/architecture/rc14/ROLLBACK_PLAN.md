# RC14 回滚方案（ROLLBACK_PLAN）

## 1. 数据库迁移回滚

Store 提供 `migrate(to=25)`，执行 MIGRATIONS[26]["down"] 逆序：

1. DROP INDEX idx_agg_verdicts_claim
2. DROP INDEX idx_question_claims_claim
3. DROP INDEX idx_paper_claims_claim
4. DROP INDEX idx_contradictions_project
5. DROP INDEX idx_findings_claim
6. DROP INDEX idx_findings_project
7. DROP INDEX idx_questions_project
8. DROP INDEX idx_papers_doi
9. DROP INDEX idx_papers_project
10. DROP TABLE aggregate_claim_verdicts
11. DROP TABLE question_claims
12. DROP TABLE paper_claims
13. DROP TABLE contradictions
14. DROP TABLE findings
15. DROP TABLE research_questions
16. DROP TABLE papers

回滚后 SCHEMA_VERSION=25，RC1–RC13 数据完整保留。

## 2. 代码回滚

RC14 为纯增量模块，只需还原以下修改：
- `runtime/sidecar/store.py`: SCHEMA_VERSION 26→25，移除 MIGRATIONS[26] 和 ~100 行新增方法
- `runtime/thesis/evidence_graph.py`: 移除 ~100 行新增服务方法
- 删除测试文件：`tests/unit/test_rc14_evidence_graph.py`, `tests/integration/test_rc14_evidence_graph_integration.py`
- 删除文档目录：`docs/architecture/rc14/`

严禁 git reset --hard / git clean。

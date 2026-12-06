# RC14 数据库迁移（DATABASE_MIGRATION）

## 1. 迁移概览

| 项目 | 值 |
| --- | --- |
| 迁移前版本 | v25（RC13 Literature Knowledge Engine） |
| 迁移后版本 | **v26（RC14 Research-grade Evidence Graph）** |
| 迁移文件 | `runtime/sidecar/store.py` → `MIGRATIONS[26]` |
| 迁移方式 | 纯增量（CREATE TABLE IF NOT EXISTS + 索引） |
| 事务性 | 支持（Store 迁移在事务内执行） |
| 幂等性 | 支持（已升级库重复迁移为 no-op） |
| 可回滚 | 支持（`MIGRATIONS[26]["down"]`） |

## 2. 迁移前后对比

### v25（已有表）
- evidence_claims, evidence_sources, evidence_segments, evidence_locators, evidence_citations
- evidence_claim_evidence, evidence_evidence_source, evidence_evidence_locator, evidence_verifications
- claim_verifications (v14), review_runs/findings/conflicts (v15), quality_runs/scores (v16)
- workflow_runs/steps/approvals (v17), revision_runs/actions/versions (v18)
- projects/memories/risks/phases/logs/tags/collection_items (v19-v20)
- thesis_documents/tasks/runs/events/checkpoints/idempotency (v21-v22)
- backups/release_logs (v23)
- project_collection_items 扩展列 + literature_search_history/literature_notes (v25)

### v26 新增 7 表 + 9 索引

**papers**: paper_id, project_id, title, authors(JSON), year, doi, venue, kind, created_at, created_by
**research_questions**: question_id, project_id, text, kind, created_at, created_by
**findings**: finding_id, project_id, claim_id, statement, confidence, created_at, created_by
**contradictions**: contradiction_id, project_id, finding_a, finding_b, detail, status, created_at, created_by
**paper_claims**: project_id, paper_id, claim_id (多对多关系)
**question_claims**: project_id, question_id, claim_id (多对多关系)
**aggregate_claim_verdicts**: verdict_id, project_id, claim_id, result, reason, evidence_ids(JSON), rule_version, model, created_at

索引：idx_papers_project, idx_papers_doi, idx_questions_project, idx_findings_project, idx_findings_claim, idx_contradictions_project, idx_paper_claims_claim, idx_question_claims_claim, idx_agg_verdicts_claim

## 3. 数据兼容性验证

- 所有语句为 CREATE TABLE IF NOT EXISTS，RC1–RC13 数据零改动。
- 无 ALTER TABLE，不修改任何既有表结构。
- 旧行读回行为不变。
- 幂等：已升级库重复迁移为 no-op。
- 可回滚：MIGRATIONS[26]["down"] 逆序 drop 索引→drop 表。

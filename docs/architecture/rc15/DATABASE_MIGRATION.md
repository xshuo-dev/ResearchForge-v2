# RC15 数据库迁移（DATABASE_MIGRATION）

## 迁移概览

| 项目 | 值 |
| --- | --- |
| 迁移前版本 | v26（RC14 Research-grade Evidence Graph） |
| 迁移后版本 | **v27（RC15 Intelligent Study Design）** |
| 迁移文件 | `runtime/sidecar/store.py` → `MIGRATIONS[27]` |
| 方式 | 纯增量（CREATE TABLE IF NOT EXISTS + 索引） |
| 事务性 | 支持（每个版本一个事务） |
| 幂等性 | 支持（已升级库重复迁移 no-op） |
| 可回滚 | 支持（MIGRATIONS[27]["down"]） |

## 新增 4 表

**study_designs**: design_id/project_id/title/kind/question_ids(JSON)/variables(JSON)/sample_size/inclusion_criteria(JSON)/exclusion_criteria(JSON)/created_at/created_by
**hypotheses**: hypothesis_id/project_id/design_id/statement/direction/type/status/confidence/supporting_evidence(JSON)/created_at/created_by
**experiment_designs**: experiment_id/project_id/hypothesis_id/design_type/treatment_groups(JSON)/control_group/outcome_measures(JSON)/randomization/blinding/power/protocol/created_at/created_by
**research_gaps**: gap_id/project_id/domain/description/evidence_covered(JSON)/evidence_missing(JSON)/severity/status/created_at/created_by

## 新增 7 索引

idx_study_designs_project, idx_hypotheses_project, idx_hypotheses_design, idx_experiment_project, idx_experiment_hypothesis, idx_research_gaps_project, idx_research_gaps_severity

## 数据兼容性

- 无 ALTER TABLE，不修改任何既有表结构或外键。
- RC1–RC14 数据零改动；旧行读回行为不变。
- 幂等：已升级库重复迁移 no-op。
- 可回滚：down 逆序 drop 索引→drop 表。

# RC16 数据库迁移（DATABASE_MIGRATION）

| 项目 | 值 |
| --- | --- |
| 迁移前 | v27 |
| 迁移后 | v28 |
| 方式 | 纯增量（CREATE TABLE IF NOT EXISTS + 索引） |
| 幂等 | 支持 |
| 回滚 | MIGRATIONS[28]["down"] |

## 新表
analysis_datasets、analysis_runs、analysis_artifacts（见 API_CONTRACT 字段）。

## 索引
idx_analysis_datasets_project, idx_analysis_runs_project, idx_analysis_runs_dataset, idx_analysis_artifacts_run。

## 兼容性
- 无 ALTER TABLE，RC1–RC15 数据零改动。
- 旧行读回不变；重复迁移 no-op；down 逆序 drop 索引→表。

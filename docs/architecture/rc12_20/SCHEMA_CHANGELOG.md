# Schema Changelog v24–v32

| 版本 | 阶段 | 新增 |
| --- | --- | --- |
| v24 | RC12 | 科研项目/工作区基础表 |
| v25 | RC13 | 文献检索历史、文献笔记、集合元数据 |
| v26 | RC14 | Evidence Graph 实体与关系 |
| v27 | RC15 | `study_designs`、`hypotheses`、`experiment_designs` |
| v28 | RC16 | `analysis_datasets`、`analysis_runs`、`analysis_artifacts` |
| v29 | RC17 | `thesis_chapter_versions`、`thesis_writing_runs` |
| v30 | RC18 | `quality_gate_runs` |
| v31 | RC19 | `collab_runs`、`collab_tasks` |
| v32 | RC20 | `research_loop_runs`、`research_loop_steps` |

## 迁移原则

- 全部为 `CREATE TABLE/INDEX IF NOT EXISTS` 增量语句。
- 每版带 `down`，迁移在事务内执行。
- 重复启动幂等；失败整体回滚。
- v11–v23 表与数据未改动。


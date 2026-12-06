# RC15 实现说明（IMPLEMENTATION）

## 修改文件清单

| 文件 | 修改内容 |
| --- | --- |
| `runtime/sidecar/store.py` | SCHEMA_VERSION 26→27；MIGRATIONS[27] v27 迁移（4 新表 + 7 索引 up/down）；Store 新增 CRUD 方法（study_designs/hypotheses/experiment_designs/research_gaps + link_hypothesis_to_claim） |
| `runtime/thesis/study_design.py` | 新增：IntelligentDesignService + 4 实体 dataclass（StudyDesign/Hypothesis/ExperimentDesign/ResearchGap）+ get_research_design 全量视图 |

## 新增文件

- `runtime/thesis/study_design.py`
- `tests/unit/test_rc15_study_design.py`（19 项）
- `tests/integration/test_rc15_study_design_integration.py`（5 项）
- `docs/architecture/rc15/`（9 份交付文档）

## 关键实现决策

- **纯增量迁移**：v27 全部 CREATE TABLE IF NOT EXISTS + 索引，RC1–RC14 数据零改动。
- **服务层校验**：空标题/空陈述/空描述拒绝；hypothesis status 白名单；重复 claim 链接幂等。
- **项目隔离**：4 张表主键均含 project_id。
- **无 LLM**：研究设计由调用者声明，服务层只做结构化存储与校验，不编造。

## 修复记录

- `create_experiment_design` INSERT 占位符从 12 修正为 13（列数 13）。
- v27 迁移块初版误插入 v26 down 列表，已重排到 MIGRATIONS 字典正确层级。

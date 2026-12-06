# RC15 回滚方案（ROLLBACK_PLAN）

## 数据库回滚

`migrate(to=26)` 执行 MIGRATIONS[27]["down"] 逆序：
1. DROP INDEX idx_research_gaps_severity
2. DROP INDEX idx_research_gaps_project
3. DROP INDEX idx_experiment_hypothesis
4. DROP INDEX idx_experiment_project
5. DROP INDEX idx_hypotheses_design
6. DROP INDEX idx_hypotheses_project
7. DROP INDEX idx_study_designs_project
8. DROP TABLE research_gaps
9. DROP TABLE experiment_designs
10. DROP TABLE hypotheses
11. DROP TABLE study_designs

回滚后 SCHEMA_VERSION=26，RC1–RC14 数据完整保留。

## 代码回滚

- `runtime/sidecar/store.py`：SCHEMA_VERSION 27→26，移除 MIGRATIONS[27] 与 RC15 新增方法。
- 删除 `runtime/thesis/study_design.py`。
- 删除 `tests/unit/test_rc15_study_design.py`、`tests/integration/test_rc15_study_design_integration.py`。
- 删除 `docs/architecture/rc15/`。

严禁 reset --hard / clean。

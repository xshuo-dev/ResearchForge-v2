# RC18 Rollback Plan

## 代码回滚

1. 删除 `runtime/thesis/quality_gate.py`。
2. 移除 `server.py` 中 `self.quality_gate`、`_rc18_quality_gate` 与 3 条路由。
3. 移除 `store.py` 中 `MIGRATIONS[30]`、4 个方法与 `_quality_gate_row`，将 `SCHEMA_VERSION` 改回 29。
4. 移除 TS 契约与 live-client 方法。

## 数据回滚

执行 `MIGRATIONS[30]["down"]`：

```sql
DROP INDEX IF EXISTS idx_quality_gate_runs_project;
DROP TABLE IF EXISTS quality_gate_runs;
```

## 风险

- 回滚会丢失门禁历史（该表为 RC18 新增，无其他模块依赖）。
- 不得使用 `git reset --hard`；按文件级补丁回退。
- 回滚前先备份 `rf.db`。


# RC20 Rollback Plan

## 代码

1. 删除 `runtime/thesis/research_loop.py`。
2. 移除 `server.py` 的 `self.research_loop`、`_rc20_research_loop` 与 4 条路由。
3. 移除 `store.py` 的 `MIGRATIONS[32]` 与闭环 CRUD，`SCHEMA_VERSION` 改回 31。
4. 移除 TS / live-client / desktop 方法。

## 数据

```sql
DROP INDEX IF EXISTS idx_research_loop_steps_run;
DROP TABLE IF EXISTS research_loop_steps;
DROP INDEX IF EXISTS idx_research_loop_runs_project;
DROP TABLE IF EXISTS research_loop_runs;
```

## 风险

- 回滚丢失闭环运行历史；论文、证据、审稿与质量门禁历史不受影响。
- 禁止 `git reset --hard`；先备份 `researchforge.db`。


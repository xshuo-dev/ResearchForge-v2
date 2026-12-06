# RC19 Rollback Plan

## 代码

1. 删除 `runtime/thesis/collaboration.py`。
2. 移除 `server.py` 的 `self.collaboration`、`_rc19_collaboration`、3 条路由与 `StoreError` 分支（若仅为本阶段新增）。
3. 移除 `store.py` 的 `MIGRATIONS[31]`、协作 CRUD 与行转换，`SCHEMA_VERSION` 改回 30。
4. 移除 `agent_registry.py` 的 5 个审稿 Agent。
5. 移除 TS/客户端方法与桌面 `sidecar_request`。

## 数据

```sql
DROP INDEX IF EXISTS idx_collab_tasks_run;
DROP TABLE IF EXISTS collab_tasks;
DROP INDEX IF EXISTS idx_collab_runs_project;
DROP TABLE IF EXISTS collab_runs;
```

## 风险

- 回滚丢失协作历史；RC6.5 审稿历史仍在 `review_*` 表中，不受影响。
- 禁止 `git reset --hard`；按文件补丁回退并先备份数据库。


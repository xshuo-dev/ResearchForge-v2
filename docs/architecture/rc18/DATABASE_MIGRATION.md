# RC18 Database Migration — v29 → v30

## 迁移定义

`runtime/sidecar/store.py` 中 `SCHEMA_VERSION = 30`，`MIGRATIONS[30]`：

```sql
CREATE TABLE IF NOT EXISTS quality_gate_runs (
  run_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  paper_ref TEXT NOT NULL DEFAULT '',
  verdict TEXT NOT NULL DEFAULT 'BLOCKED',
  reasons_json TEXT NOT NULL DEFAULT '[]',
  citation_summary_json TEXT NOT NULL DEFAULT '{}',
  claim_summary_json TEXT NOT NULL DEFAULT '{}',
  quality_run_id TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (project_id, run_id)
);
CREATE INDEX IF NOT EXISTS idx_quality_gate_runs_project
  ON quality_gate_runs(project_id, created_at);
```

`down`：先删索引再删表。

## 兼容性

- 纯新增表，不触碰 v11–v29 任何表。
- 迁移在 `Store.migrate()` 的事务中执行，失败整体回滚。
- `CREATE TABLE/INDEX IF NOT EXISTS` 保证重复启动幂等。
- 旧数据（论文、文献、证据、章节、版本、写作运行）保持可读。

## 验证

`tests/unit/test_rc18_quality_gate.py` 验证：

- `SCHEMA_VERSION >= 30` 且 `store.schema_version == SCHEMA_VERSION`；
- `quality_gate_runs` 表存在；
- `store.migrate()` 重复调用返回同一版本；
- 写入后可读、列表按时间倒序。


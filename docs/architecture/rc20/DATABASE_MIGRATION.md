# RC20 Database Migration — v31 → v32

## 新增表

```sql
CREATE TABLE IF NOT EXISTS research_loop_runs (
  run_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  topic TEXT NOT NULL DEFAULT '',
  paper_ref TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'running',
  step_count INTEGER NOT NULL DEFAULT 0,
  completed_steps INTEGER NOT NULL DEFAULT 0,
  blocked_steps INTEGER NOT NULL DEFAULT 0,
  failed_steps INTEGER NOT NULL DEFAULT 0,
  options_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  finished_at TEXT NOT NULL DEFAULT '',
  created_by TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (project_id, run_id)
);

CREATE TABLE IF NOT EXISTS research_loop_steps (
  step_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  name TEXT NOT NULL,
  ordinal INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'pending',
  detail_json TEXT NOT NULL DEFAULT '{}',
  error TEXT NOT NULL DEFAULT '',
  started_at TEXT NOT NULL DEFAULT '',
  finished_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (project_id, step_id)
);
```

索引：`idx_research_loop_runs_project`、`idx_research_loop_steps_run`。

## 兼容性

- 纯新增；v11–v31 表与数据不动。
- 事务迁移，失败回滚；重复启动幂等。
- 与 RC18 `quality_gate_runs`、RC19 `collab_runs` 通过 detail 中的 ID 关联，不复制数据。


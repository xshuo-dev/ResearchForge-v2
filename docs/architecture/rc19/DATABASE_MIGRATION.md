# RC19 Database Migration — v30 → v31

## 新增表

```sql
CREATE TABLE IF NOT EXISTS collab_runs (
  run_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  paper_ref TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'running',
  reviewer_count INTEGER NOT NULL DEFAULT 0,
  task_count INTEGER NOT NULL DEFAULT 0,
  failed_tasks INTEGER NOT NULL DEFAULT 0,
  total_tokens INTEGER NOT NULL DEFAULT 0,
  estimated_cost_usd REAL NOT NULL DEFAULT 0,
  execution_mode TEXT NOT NULL DEFAULT 'deterministic',
  review_run_id TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  finished_at TEXT NOT NULL DEFAULT '',
  created_by TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (project_id, run_id)
);

CREATE TABLE IF NOT EXISTS collab_tasks (
  task_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  agent_id TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0,
  elapsed_ms INTEGER NOT NULL DEFAULT 0,
  prompt_tokens INTEGER NOT NULL DEFAULT 0,
  completion_tokens INTEGER NOT NULL DEFAULT 0,
  total_tokens INTEGER NOT NULL DEFAULT 0,
  finding_count INTEGER NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT '',
  started_at TEXT NOT NULL DEFAULT '',
  finished_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (project_id, task_id)
);
```

索引：`idx_collab_runs_project`、`idx_collab_tasks_run`。

## 兼容性

- 纯新增，不改动 v11–v30 表。
- 与 RC6.5 的 `review_runs` / `review_findings` / `review_conflicts` 通过 `review_run_id` 关联，不复制审稿数据。
- 事务迁移，失败回滚；重复启动幂等。

## 验证

- `test_schema_v31_is_additive_and_idempotent`：表存在、版本一致、重复 migrate 稳定。
- 集成测试在真实 sidecar 数据库中写入并读回协作运行与任务。


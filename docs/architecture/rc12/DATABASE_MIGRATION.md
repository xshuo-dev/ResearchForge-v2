# RC12 数据库迁移说明（DATABASE_MIGRATION）

## 1. 迁移概览

| 项目 | 值 |
| --- | --- |
| 迁移前版本 | v23（RC11.4 Durable Task Engine） |
| 迁移后版本 | **v24（RC12 Research Project Management）** |
| 声明位置 | `runtime/sidecar/store.py` 第 73 行 `SCHEMA_VERSION = 24` |
| 迁移块位置 | `runtime/sidecar/store.py` 第 1113–1183 行 `MIGRATIONS[24]` |
| 迁移性质 | **纯增量**（无删表、无改列、无数据重写） |

## 2. 迁移前后对比

### 2.1 `projects` 表（v23 → v24 新增列）

| 新列 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `research_questions` | TEXT | `'[]'` | 研究问题列表（JSON） |
| `scope` | TEXT | `''` | 研究范围 |
| `method` | TEXT | `''` | 研究方法 |
| `tags` | TEXT | `'[]'` | 标签列表（JSON） |
| `members` | TEXT | `'[]'` | 成员列表（JSON） |
| `config` | TEXT | `'{}'` | 项目配置（JSON） |
| `goals` | TEXT | `'[]'` | 项目目标列表（JSON） |

所有新列均为可选（带默认值），RC1–RC11 写入的旧行读回行为不变。

### 2.2 新表 `project_memories`

```sql
CREATE TABLE IF NOT EXISTS project_memories (
    project_id TEXT NOT NULL,
    memory_id  TEXT NOT NULL,
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, memory_id)
);
```

- 主键 `(project_id, memory_id)` 强制**项目隔离**，记忆不跨项目。
- `kind` ∈ `PROJECT_MEMORY_KINDS`（goal / open_question / limitation）。

### 2.3 新表 `project_risks`

```sql
CREATE TABLE IF NOT EXISTS project_risks (
    project_id TEXT NOT NULL,
    risk_id    TEXT NOT NULL,
    title      TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    severity   TEXT NOT NULL DEFAULT 'medium',
    status     TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, risk_id)
);
```

- `severity` ∈ `PROJECT_RISK_SEVERITIES`（low/medium/high/critical）。
- `status` ∈ `PROJECT_RISK_STATUSES`（open/mitigated/accepted/closed）。

### 2.4 `dag_nodes` 表（v24 新增列）

| 新列 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `priority` | INTEGER | `0` | 节点优先级 |
| `assignee` | TEXT | `''` | 指派 Agent |
| `requires_approval` | INTEGER | `0` | 是否需要审批 |
| `approval_state` | TEXT | `''` | 审批状态 |
| `outputs` | TEXT | `'[]'` | 节点输出（JSON） |
| `log_path` | TEXT | `''` | 节点日志路径 |

### 2.5 `dag_runs` 表（v24 新增列）

| 新列 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `paused` | INTEGER | `0` | 运行暂停标志 |

### 2.6 新增索引

```sql
CREATE INDEX IF NOT EXISTS idx_project_memories_project ON project_memories(project_id, kind);
CREATE INDEX IF NOT EXISTS idx_project_risks_project ON project_risks(project_id, status);
```

## 3. Up / Down 迁移

- **Up**（`MIGRATIONS[24]["up"]`）：7 条 `ALTER TABLE projects ADD COLUMN` + 2 个 `CREATE TABLE IF NOT EXISTS` + 6 条 `ALTER TABLE dag_nodes ADD COLUMN` + 1 条 `ALTER TABLE dag_runs ADD COLUMN` + 2 个 `CREATE INDEX IF NOT EXISTS`。
- **Down**（`MIGRATIONS[24]["down"]`）：逆序删除索引、表、列。

## 4. 迁移保证

1. **事务性**：迁移在事务内逐版本应用，失败回滚，不留下半迁移状态。
2. **幂等性**：全部使用 `IF NOT EXISTS` / `ADD COLUMN`，重复启动为 no-op。
3. **数据保留**：纯增量，v23 的表、数据、外键语义完整保留，无静默丢弃。
4. **兼容性**：旧 EvidenceLedger 及 RC1–RC11 数据结构不变，读回行为一致。
5. **回滚**：`migrate(to=23)` 可完整回退 v24 的表、列、索引。

## 5. 迁移验证

- 真实数据库操作：RC12 单元/集成/E2E 测试均通过真实 SQLite 验证实体持久化、关系完整性与迁移幂等。
- 迁移成功：v23 库升级到 v24 无报错；重复迁移（已升级库再迁移）为 no-op。
- 回滚验证：`down` 列表完整，回退后恢复 v23 结构。

## 6. 结论

v23 → v24 迁移**纯增量、可回滚、幂等、数据零丢失**。**PASS**

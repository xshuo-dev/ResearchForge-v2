# RC13 数据库迁移（DATABASE_MIGRATION）

## 1. 迁移概览

| 项目 | 值 |
| --- | --- |
| 迁移前版本 | v24（RC12 Research Project Management） |
| 迁移后版本 | **v25（RC13 Literature Knowledge Engine）** |
| 迁移文件 | `runtime/sidecar/store.py` → `MIGRATIONS[25]` |
| 迁移方式 | 纯增量（`CREATE TABLE IF NOT EXISTS` + `ALTER TABLE ... ADD COLUMN`） |
| 事务性 | 支持（Store 迁移在事务内执行） |
| 幂等性 | 支持（已升级库重复迁移为 no-op） |
| 可回滚 | 支持（`MIGRATIONS[25]["down"]`） |

## 2. 迁移前后对比

### 迁移前（v24）

- `project_collection_items`：原有列（project_id、item_id、title、url、doi、tags、notes 等），无文献元数据扩展。
- 无检索历史表、无文献笔记表。

### 迁移后（v25）

**`project_collection_items` 扩展 7 列（全部带默认值，旧行读回行为不变）**

| 列 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `abstract` | TEXT | `''` | 摘要 |
| `keywords` | TEXT | `'[]'` | 关键词（JSON 数组） |
| `citation_count` | INTEGER | `0` | 引用数 |
| `literature_type` | TEXT | `''` | 文献类型（journal/conference/preprint 等） |
| `data_source` | TEXT | `''` | 来源数据源（crossref/openalex/semantic_scholar/arxiv） |
| `source_trust` | TEXT | `'unknown'` | 来源可信度 |
| `quality_score` | REAL | `0.0` | 质量评分 |

**新表 `literature_search_history`（检索历史，可审计可复现）**

| 列 | 说明 |
| --- | --- |
| `project_id, search_id` | 复合主键，项目级隔离 |
| `query, strategy, providers, filters` | 检索策略 |
| `result_count, elapsed_ms, status` | 结果数、耗时、状态 |
| `created_at` | 检索时间 |

**新表 `literature_notes`（文献阅读笔记，项目+集合项隔离）**

| 列 | 说明 |
| --- | --- |
| `project_id, item_id, note_id` | 复合主键 |
| `body, kind` | 笔记内容与类型 |
| `created_at, updated_at` | 时间戳 |

**新索引**

- `idx_search_history_project ON literature_search_history(project_id, created_at)`
- `idx_literature_notes_item ON literature_notes(project_id, item_id, created_at)`

## 3. 数据兼容性验证

- **纯增量**：所有语句为 `CREATE TABLE IF NOT EXISTS` 或 `ALTER TABLE ... ADD COLUMN`，RC1–RC12 既有行不受影响。
- **旧行可读**：迁移前写入的集合项行读回行为不变（新列取默认值 `''`/`'[]'`/`0`/`0.0`/`'unknown'`）。
- **幂等**：已处于 v25 的数据库再次执行迁移为 no-op。
- **可回滚**：`migrate(to=24)` 完整回退（drop 索引 → drop 表 → drop 列，逆序执行）。
- **外键语义**：未改动任何既有表结构或外键，仅追加列与新表。

## 4. 迁移执行证据

- 迁移代码：`runtime/sidecar/store.py` `MIGRATIONS[25]`（含 `up`/`down` 列表）。
- RC13 集成测试 `test_rc13_literature_integration.py` 使用真实 Store 执行 v25 迁移并验证新表写入与旧数据读回。

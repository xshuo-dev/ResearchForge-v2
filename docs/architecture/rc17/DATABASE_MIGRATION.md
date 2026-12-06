# RC17 数据库迁移（DATABASE_MIGRATION）

| 项目 | 值 |
| --- | --- |
| 迁移前 | v28（RC16） |
| 迁移后 | v29（RC17） |
| 方式 | 纯增量（`CREATE TABLE IF NOT EXISTS` + 索引） |
| 幂等 | 支持（重复 `migrate()` 为 no-op，已有测试覆盖） |
| 回滚 | `MIGRATIONS[29]["down"]`（逆序 drop 索引→表） |

## 新表

### thesis_chapter_versions

| 列 | 类型 | 说明 |
| --- | --- | --- |
| version_id | TEXT | 主键之一（`PRIMARY KEY (project_id, version_id)`） |
| project_id | TEXT | 项目归属 |
| chapter_id | TEXT | 章节 |
| version | INTEGER | 章节版本号 |
| title | TEXT | 当时的章节标题 |
| body | TEXT | 当时的正文（不可变） |
| body_sha256 | TEXT | 正文哈希 |
| created_at | TEXT | 追加时间 |
| created_by | TEXT | `before_ai_save` / `ai:<mode>` / `before_restore` / `restore:<vid>` |

### thesis_writing_runs

| 列 | 类型 | 说明 |
| --- | --- | --- |
| run_id | TEXT | 主键之一 |
| project_id | TEXT | 项目归属 |
| chapter_id | TEXT | 章节（大纲为空串） |
| kind | TEXT | `outline` / `chapter` |
| mode | TEXT | `outline` / `draft` / `rewrite` / `expand` / `polish` |
| model / provider | TEXT | 真实模型与供应商 |
| prompt_tokens / completion_tokens / total_tokens | INTEGER | 真实用量 |
| elapsed_ms | INTEGER | 真实耗时 |
| saved | INTEGER | 是否落盘到章节 |
| output_sha256 | TEXT | 生成文本哈希 |
| created_at / created_by | TEXT | 记录时间与来源 |

## 索引

- `idx_thesis_chapter_versions_chapter (project_id, chapter_id)`
- `idx_thesis_writing_runs_project (project_id, created_at)`

## 兼容性

- 无 `ALTER TABLE`，RC1–RC16 表与行零改动。
- 旧库升级后历史版本表为空；首次保存章节开始积累。
- 回滚只删除本阶段两张表，不影响 `thesis_chapters`/`thesis_documents`。

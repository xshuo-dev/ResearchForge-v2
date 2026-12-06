# RC13 回滚方案（ROLLBACK_PLAN）

## 1. 回滚目标

将系统从 RC13（Schema v25）安全回退到 RC12（Schema v24），保留 RC1–RC12 数据与功能，不破坏工作区。

## 2. 回滚方式

### 2.1 数据库迁移回滚

Store 提供 `migrate(to=24)`，执行 `MIGRATIONS[25]["down"]`，逆序执行：

1. `DROP INDEX IF EXISTS idx_literature_notes_item`
2. `DROP INDEX IF EXISTS idx_search_history_project`
3. `DROP TABLE IF EXISTS literature_notes`
4. `DROP TABLE IF EXISTS literature_search_history`
5. `ALTER TABLE project_collection_items DROP COLUMN quality_score`
6. `ALTER TABLE project_collection_items DROP COLUMN source_trust`
7. `ALTER TABLE project_collection_items DROP COLUMN data_source`
8. `ALTER TABLE project_collection_items DROP COLUMN literature_type`
9. `ALTER TABLE project_collection_items DROP COLUMN citation_count`
10. `ALTER TABLE project_collection_items DROP COLUMN keywords`
11. `ALTER TABLE project_collection_items DROP COLUMN abstract`

回滚后 `SCHEMA_VERSION` 回到 24，RC1–RC12 数据完整保留。

### 2.2 代码回滚

RC13 为纯增量实现，回滚只需移除以下新增文件与改动：

**删除新增文件**

- `runtime/thesis/literature_search.py`
- `runtime/thesis/literature_reader.py`
- `runtime/thesis/document_import.py`
- `tests/unit/test_rc13_literature_engine.py`
- `tests/integration/test_rc13_literature_integration.py`
- `tests/integration/test_rc13_literature_e2e.py`
- `packages/workbench-ui/src/components/pages/LiteratureLibrary.tsx`
- `docs/architecture/rc13/`（文档目录）

**还原修改文件**

- `runtime/sidecar/store.py`（SCHEMA_VERSION 与 MIGRATIONS[25]）
- `runtime/sidecar/server.py`（RC13 路由与构造器注入）
- `runtime/thesis/literature.py`（Work 字段）
- `runtime/thesis/project_manager.py`（文献服务方法）
- `packages/contracts/ts/types.ts`、`client.ts`
- `apps/web/src/live-client.ts`
- `apps/desktop/src/client.ts`、`lib.rs`
- `packages/workbench-ui/src/components/pages/Projects.tsx`、`styles.css`

## 3. 回滚验证

1. `migrate(to=24)` 后 `PRAGMA user_version` 返回 24。
2. `literature_search_history`、`literature_notes` 表已删除。
3. `project_collection_items` 扩展列已移除，旧列结构恢复。
4. RC1–RC12 既有测试全部通过（480 单元 + 250 集成基线）。

## 4. 回滚风险

- 回滚会删除 RC13 期间写入的检索历史与文献笔记数据，执行前应先备份数据库。
- 代码回滚涉及未提交改动，必须通过 Git diff 精确定位 RC13 改动范围，避免误删 RC1–RC12 工作。
- 严禁 `git reset --hard` / `git clean` 等破坏性操作。

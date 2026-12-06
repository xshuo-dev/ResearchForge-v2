# RC17 回滚方案（ROLLBACK_PLAN）

## 数据库

- `store.migrate(to=28)` 执行 `MIGRATIONS[29]["down"]`：
  逆序删除两个索引、`thesis_writing_runs`、`thesis_chapter_versions`。
- 不影响 `thesis_projects` / `thesis_chapters` / `thesis_documents` 及 RC1–RC16 全部表。
- 回滚前若已产生版本数据，需先导出（`SELECT * FROM thesis_chapter_versions`）留存，
  因为 down 会删除这两张表；`thesis_chapters` 的当前正文不受影响。

## 代码

回滚点（均为新增文件或新增代码块，删除即可回到 v28 行为）：

1. `runtime/thesis/pdf_export.py`（整文件新增）
2. `runtime/sidecar/store.py`：`MIGRATIONS[29]` 与 6 个 RC17 方法
3. `runtime/thesis/service.py`：`_append_chapter_version`、`_record_writing_run`、
   `chapter_versions`、`chapter_version`、`restore_chapter_version`、`writing_runs`
   及 `export(format=...)` 分支
4. `runtime/sidecar/server.py`：4 条路由、2 个序列化助手、export 的 `format` 透传
5. 契约与测试文件：`types.ts`、`client.ts`、两个 RC17 测试文件、`docs/architecture/rc17/`

## 回滚步骤

1. `git diff` 定位上述文件（不执行 commit/reset）。
2. 先 `store.migrate(to=28)`（需在服务停止时执行）。
3. 撤销代码改动（或保留代码但保持 v28，因 v29 方法不被调用时无副作用）。
4. 运行 `tests/unit` 与 `tests/integration` 确认回到 RC16 基线。

## 风险

- 回滚后已保存的版本历史丢失（表被删除）；当前正文仍在 `thesis_chapters`。
- 不回滚时，v29 表为空，行为与 v28 完全一致（纯增量保证）。

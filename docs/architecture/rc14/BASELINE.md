# RC14 基线（BASELINE）

## 1. 执行前基线核验

| 项目 | 值 |
| --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`（未改变） |
| 当前版本 | v25（RC13 Literature Knowledge Engine） |
| 目标版本 | **v26（RC14 Research-grade Evidence Graph）** |
| 工作区改动 | 约 210+ 项未提交改动（含 RC1–RC13 + RC14 新增），全部保留 |

## 2. 保护措施执行记录

- 未执行 `git reset`、`git clean`、`git rebase`。
- 未创建任何 Commit、未 push。
- 未删除任何现有文件、未覆盖 RC1–RC13 既有实现。
- 数据库仅增量迁移 v25 → v26，RC1–RC13 数据零改动。

## 3. RC13 交接状态确认

- RC13 验收通过（见 `docs/architecture/rc13/ACCEPTANCE_REPORT.md`）。
- RC13 交付物（检索引擎、DOI、文档导入、阅读 Agent、笔记、迁移 v25）全部保留。
- Schema 当前版本确认为 v25。

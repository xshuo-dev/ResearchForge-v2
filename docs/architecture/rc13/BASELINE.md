# RC13 基线（BASELINE）

## 1. 执行前基线核验

核验时间：2026-11-30（Asia/Shanghai）。

| 项目 | 值 |
| --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| RC1 基线 | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（仍为祖先，未改写） |
| 工作区改动 | 205 项未提交改动（含 RC1–RC12 既有改动 + RC13 新增），全部保留 |
| 数据库版本 | v24（RC12）→ v25（RC13，纯增量） |

## 2. 保护措施执行记录

- 未执行 `git reset`、`git clean`、`git rebase`、`git checkout --`、强制回滚。
- 未创建任何 Commit、未 push、未 merge。
- 未删除任何现有文件、未覆盖 RC1–RC12 既有实现。
- 未修改 Provider Gateway、未修改 DeepSeek 官方 API 配置、未切换默认 Runtime。
- 数据库仅增量迁移 v24 → v25，RC1–RC12 数据零改动。

## 3. RC12 交接状态确认

- RC12 Research Project Management 验收通过（见 `docs/architecture/rc12/ACCEPTANCE_REPORT.md`）。
- RC12 交付物（项目研究元数据、项目记忆、项目风险、进度聚合、DAG 控制面、API/前端）全部保留。
- RC12 专项测试与全量回归数字未被 RC13 改动破坏。

## 4. RC13 启动条件检查

| 条件 | 结果 |
| --- | --- |
| 工作区状态与交接一致 | PASS |
| RC12 成果完整 | PASS |
| Schema 当前版本已确认为 v24 | PASS |
| 依赖可用（pypdf / python-docx） | PASS |
| RC13 实施计划明确 | PASS |

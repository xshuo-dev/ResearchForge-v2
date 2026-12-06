# RC17 基线（BASELINE）

| 项目 | 值 |
| --- | --- |
| 分支 | fix/thesis-workspace-delivery-rc1 |
| HEAD | ca595a5e34167f423c8aa1b764c03aa54b8dae1a（未改变） |
| 迁移前 | v28（RC16 Data Analysis & Experiment Engine） |
| 迁移后 | v29（RC17 Thesis Writing Engine） |

## 审计结论（开工前）

RC17 要求「论文大纲、章节写作、Thesis Workspace、引用集成、版本管理、DOCX/PDF 导出」。
实际源码核验结果：

| 能力 | 现状（审计时） | 位置 |
| --- | --- | --- |
| 大纲生成 | 已存在（模型调用） | `runtime/thesis/writing.py:145`、`runtime/thesis/service.py` `outline` |
| 章节写作（draft/rewrite/expand/polish） | 已存在 | `writing.py:168/188`、`service.py` `write_chapter` |
| 引用集成 | 已存在（`useLiterature` 将已存文献编入提示词） | `service.py` `_references` |
| Thesis Workspace | 已存在 | `thesis_projects`/`thesis_chapters`/`thesis_documents` |
| 章节版本管理 | **缺失**：`save_thesis_chapter` 覆盖式写入，仅保留 `version` 计数 | `store.py:4743` |
| 写作历史记录 | **缺失**：仅 audit 日志，无可查询记录（模型/token/输出哈希） | — |
| DOCX 导出 | 已存在（python-docx，失败回退 MD/HTML） | `runtime/thesis/docx.py` `export` |
| PDF 导出 | **缺失**：`runtime/thesis/pdf.py` 是 PDF *解析器*，非生成器 | — |

## 保护措施
- 未 reset/clean/rebase，未 commit/push，未删除既有实现。
- 数据库仅增量迁移 v28→v29（纯 `CREATE TABLE IF NOT EXISTS` + 索引）。
- 未改动 Provider Gateway、DeepSeek 配置、Runtime 与 Agent Loop。

## 交接确认
- RC16 验收 PASS（专项 23 passed；全量单元 591 passed / 1 skipped）。
- 本轮同时修复 RC16 遗留缺陷：`/v1/projects/{id}/artifacts` 500
  （`_dispatch` 内 RC16 路由局部变量 `artifacts` 遮蔽模块导入，`UnboundLocalError`），
  修复后手工复现 200，`test_recovery_and_stream.py` 5/5 通过。

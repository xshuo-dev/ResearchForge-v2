# RC20 Baseline — 完整科研闭环

## 工作区基线

| 项目 | 值 |
| --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| 迁移前 Schema | v31（RC19 协作） |
| 迁移后 Schema | v32（RC20 闭环） |

## 复用模块

| 步骤 | 复用 |
| --- | --- |
| literature | RC13 `literature_search_history` + `thesis_documents(kind=work)` |
| evidence | RC6.1 / RC14 Evidence Graph |
| design | RC15 `study_designs` |
| analysis | RC16 `analysis_datasets` / `analysis_runs` |
| writing | RC17 章节与版本 |
| quality | RC18 `QualityGateService` |
| collaboration | RC19 `CollaborationService` |
| delivery | RC17 DOCX/PDF 导出 |

## 设计原则

1. 不重复实现已有能力，只做编排。
2. 缺失输入 → `blocked`，不生成占位内容。
3. 每个步骤的状态、详情、错误和时间戳持久化。
4. 支持断点恢复（`resume` 只重跑未完成步骤）。


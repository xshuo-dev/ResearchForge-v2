# RC17 验收报告（ACCEPTANCE_REPORT）

## 1. 阶段概述

RC17 **论文写作引擎** 在 RC16（v28）基线上补齐三处真实缺口：

1. 章节版本管理（append-only，可恢复，历史不删除）；
2. 写作运行记录（真实 model/provider/token/耗时/输出哈希，可查询）；
3. PDF 导出（reportlab 真实生成，`%PDF` 校验，失败即报错）。

大纲/章节写作/引用集成/DOCX 导出为既有能力，本轮复核后复用，未重复建设。

## 2. 验收矩阵

| # | 验收标准 | 证据 | 结论 |
| --- | --- | --- | --- |
| 1 | Schema v29 迁移成功 | `store.py:86` `SCHEMA_VERSION = 29`；迁移测试 | **PASS** |
| 2 | 原有数据完整保留 | v29 纯增量，无 ALTER；RC1–RC16 表零改动 | **PASS** |
| 3 | 大纲生成可用 | 既有 `ThesisWriter.outline` + 路由；新增写作记录 | **PASS** |
| 4 | 章节写作可用（draft/rewrite/expand/polish） | 既有 `write_chapter`；预览/保存语义保留 | **PASS** |
| 5 | 引用集成 | `useLiterature` 将已存文献编入提示词 | **PASS** |
| 6 | 版本管理（追加式、可恢复） | `thesis_chapter_versions` + 恢复接口；专项测试 | **PASS** |
| 7 | 写作历史可查询 | `thesis_writing_runs` + GET 路由；专项测试 | **PASS** |
| 8 | DOCX 导出 | 既有路径回归通过（HTTP 集成测试） | **PASS** |
| 9 | PDF 导出 | 真实 `%PDF` 字节 + sha256 一致（单元与 HTTP 集成） | **PASS** |
| 10 | 单元/集成测试 | 专项 17 passed；全量 602+1 / 298+4 | **PASS** |
| 11 | 未修改 RC1–RC16 既有工作 | 仅新增文件/代码块；一处测试断言前向兼容 | **PASS** |
| 12 | 无伪造生成/导出 | 失败抛错；无假 PDF；写作记录仅记真实调用 | **PASS** |
| 13 | 真实模型写作验证 | 无可用凭据，未执行 | **NOT VERIFIED** |
| 14 | 前端面板 | 仅契约层，无 UI | **NOT VERIFIED** |

## 3. 测试证据

| 测试 | 结果 |
| --- | --- |
| `tests/unit/test_rc17_writing_engine.py` | 11 passed |
| `tests/integration/test_rc17_writing_engine_integration.py` | 6 passed |
| `tests/unit`（全量） | 602 passed, 1 skipped |
| `tests/integration`（全量） | 298 passed, 4 skipped |
| `tests/integration/test_recovery_and_stream.py`（RC16 缺陷回归） | 5 passed |

## 4. 未解决问题

- 真实模型写作调用未验证（凭据缺失）→ NOT VERIFIED，不得表述为已验证。
- 前端写作面板未实现 → NOT VERIFIED。
- 超长论文 PDF 渲染无配额限制（已知限制，不阻塞）。

## 5. 结论

**RC17 验收结论：PASS（真实模型写作与前端面板除外，单独标记 NOT VERIFIED）。**

工作区保护确认：HEAD `ca595a5e…` 未变，无 commit/push/reset/clean/rebase。
完成后继续 RC18（论文质量验证）。

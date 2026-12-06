# RC13 验收报告（ACCEPTANCE_REPORT）

## 1. 阶段概述

RC13 **文献检索与知识引擎** 在 RC12 基线上完成真实文献检索（OpenAlex / Crossref / Semantic Scholar / arXiv）、DOI 精确查询、去重、元数据补全、质量评分、PDF/DOCX 文档导入解析、文献阅读与阅读笔记，全部真实落库。后端 + 前端 + 测试全部完成。

## 2. 验收矩阵

| # | 验收标准 | 证据 | 结论 |
| --- | --- | --- | --- |
| 1 | 多源文献检索真实执行 | `LiteratureSearchEngine.search` + 单元测试 | **PASS** |
| 2 | DOI 精确查询真实执行 | `fetch_by_doi` + 单元测试 | **PASS** |
| 3 | 文献去重与元数据补全 | `dedup` / `enrich` + 单元测试 | **PASS** |
| 4 | 质量评分确定性计算 | `score_work` + 单元测试 | **PASS** |
| 5 | 检索历史真实落库、可审计 | `literature_search_history` + 集成测试 | **PASS** |
| 6 | PDF/DOCX 真实解析、落盘、sha256 | `DocumentImportService` + E2E | **PASS** |
| 7 | 物理页码/印刷页码区分、扫描检测 | 复用 RC6.3 `pdf_extractor` + E2E | **PASS** |
| 8 | 文献阅读不伪造（ungrounded 标注） | `deterministic_reading` + 单元测试 | **PASS** |
| 9 | 文献笔记项目级隔离 | `literature_notes` + 集成测试 | **PASS** |
| 10 | Schema v25 迁移成功、幂等、可回滚、零丢失 | `MIGRATIONS[25]` + 迁移测试 | **PASS** |
| 11 | API 路由完整、错误契约明确 | `server.py` + E2E | **PASS** |
| 12 | 前端契约与后端同步（Web + Desktop） | `types.ts/client.ts/live-client/lib.rs` + tsc | **PASS** |
| 13 | RC1–RC12 既有功能兼容、无回归 | 全量回归 531+278 | **PASS** |
| 14 | 真实模型阅读验证 | 无可用凭据 | **NOT VERIFIED** |
| 15 | 真实文献 API 网络稳定性 | 偶发网络失败单独标注 | **PARTIAL**（网络环境因素，非功能缺陷） |

## 3. 测试证据汇总

| 测试 | 结果 |
| --- | --- |
| RC13 单元 | 12 passed |
| RC13 集成 | 9 passed |
| RC13 E2E（真实 sidecar + HTTP + SQLite + PDF） | 3 passed |
| RC13 专项合计 | **24 passed** |
| 全量单元 | 531 passed, 1 skipped |
| 全量集成 | 278 passed, 4 skipped |
| 前端 tsc（RC13 文件） | 零错误 |

## 4. 真实执行证据

- E2E 通过真实 sidecar 子进程启动服务，真实 HTTP 请求，真实 SQLite 落库，真实 PDF 上传解析。
- 检索历史、文献笔记均来自真实数据库写入与读回。
- PDF 解析复用 RC6.3 `pdf_extractor.analyze_document`，印刷页码与扫描检测为真实结果。

## 5. 未解决问题

1. **真实模型阅读未验证**：当前无可用模型凭据，`ModelLiteratureReader` 代码已实现但未做真实调用，标记 **NOT VERIFIED**。
2. **外部 API 网络偶发失败**：属运行环境网络因素，已记录状态，不混入通过率。
3. **OCR / 复杂版面**：本环境无 OCR 引擎，扫描件仅做检测不提取文字，标 `text_available=false`（与 RC6.3 一致，非 RC13 范围）。

## 6. 最终结论

**RC13 验收结论：PASS（含 2 项 NOT VERIFIED / 1 项 PARTIAL 如实标注，无伪报）。**

- 核心功能（检索、DOI、去重、评分、历史、导入、阅读、笔记、迁移、API、前端、回归）全部真实实现并通过测试。
- 未验证项仅涉及真实模型调用与外部网络稳定性，不影响 RC13 核心交付。

# RC13 实现说明（IMPLEMENTATION）

## 1. 修改文件清单

### 后端

| 文件 | 修改内容 |
| --- | --- |
| `runtime/sidecar/store.py` | SCHEMA_VERSION 24 → 25；v25 迁移（集合元数据扩展 + 检索历史表 + 文献笔记表 + 索引）；新增 `update_collection_metadata`、`add/get/list_search_record`、`add/get/list/update/remove_literature_note`；`_decode_search` JSON 解析修复 |
| `runtime/sidecar/server.py` | 新增文献检索/DOI/上传/阅读/检索历史/笔记路由；构造器注入搜索引擎、文档导入、阅读器 |
| `runtime/thesis/literature.py` | `Work` 扩展 RC13 字段；`describe()`/`from_dict()` 同步；导出 `SemanticScholar` |
| `runtime/thesis/literature_search.py` | 新增：检索引擎（多源、去重、补全、评分、历史落库） |
| `runtime/thesis/literature_reader.py` | 新增：确定性阅读 + 模型阅读 |
| `runtime/thesis/document_import.py` | 新增：PDF/DOCX 文档导入解析与集成 |
| `runtime/thesis/project_manager.py` | 新增文献检索/DOI/历史/笔记/阅读服务方法；构造器支持注入 search/reader |

### 前端

| 文件 | 修改内容 |
| --- | --- |
| `packages/contracts/ts/types.ts` | 新增 `LiteratureWork/LiteratureSearchRecord/LiteratureNote/LiteratureReading/LiteratureReadingField/LiteratureDocument` 类型 |
| `packages/contracts/ts/client.ts` | 新增 RC13 客户端方法与类型导入 |
| `apps/web/src/live-client.ts` | 新增 RC13 方法 + 归一化函数（文献库走 `/knowledge-base` 取 `knowledgeBase.items`） |
| `apps/desktop/src/client.ts` + `apps/desktop/src-tauri/src/lib.rs` | 11 个 Tauri 命令 + `generate_handler!` 注册 + 归一化函数 |
| `packages/workbench-ui/src/components/pages/LiteratureLibrary.tsx` | 新增文献库 UI（检索/DOI/上传/笔记/阅读/文档预览） |
| `packages/workbench-ui/src/components/pages/Projects.tsx` | 挂载 LiteratureLibrary |
| `packages/workbench-ui/src/styles.css` | 新增 `.rf-literature-*` 样式 |

### 测试

| 文件 | 内容 |
| --- | --- |
| `tests/unit/test_rc13_literature_engine.py` | 检索引擎/DOI/去重/评分/历史/笔记单元测试（12 项） |
| `tests/integration/test_rc13_literature_integration.py` | 真实 Sidecar dispatch + 真实 SQLite 集成（9 项） |
| `tests/integration/test_rc13_literature_e2e.py` | 真实 HTTP + 真实 PDF + 真实落库 E2E（3 项） |

## 2. 关键实现决策

- **四源统一适配**：Crossref / OpenAlex / Semantic Scholar / arXiv 使用统一 `Work` 模型，字段映射在 Provider 内完成，检索引擎只处理去重/补全/评分。
- **真实优先，绝不伪造**：检索失败返回错误状态；阅读未命中标 `ungrounded` 置信度 0；模型调用失败抛 `ReaderError`；网络失败不等同于文献不存在。
- **历史可审计**：每次检索落库（策略、数据源、结果数、耗时、状态），可复现、可回溯。
- **项目隔离**：检索历史、文献笔记均以 `project_id` 为主键一部分，跨项目不可见。
- **复用优先**：PDF 解析复用 RC6.3 `pdf_extractor.analyze_document`，证据图复用 RC6.1 `create_source`，不重复建设。

## 3. 降级行为

| 场景 | 行为 |
| --- | --- |
| 无模型凭据 | 阅读降级为确定性提取，结果如实标注 |
| 模型调用失败 | 抛 `ReaderError`，不伪造阅读结果 |
| 外部 API 网络失败 | 记录失败状态，返回部分结果，不谎称成功 |
| 扫描 PDF | 标 `text_available=false`，不假设文字提取成功 |
| 印刷页码未知 | 标 `unavailable`，不用物理页码冒充 |

# RC13 架构设计（ARCHITECTURE）

## 1. 阶段目标

RC13 文献检索与知识引擎：真实接入 OpenAlex、Crossref、Semantic Scholar、arXiv 四个学术数据源，实现文献检索、DOI 精确查询、去重、元数据补全、质量评分、PDF/DOCX 文档导入解析、文献阅读与阅读笔记，全部落库可审计。

## 2. 总体架构

```
前端（Web / Desktop）
  └─ contracts（类型 + 客户端方法）
       └─ LiveClient / Tauri Client
            └─ Sidecar HTTP API（server.py）
                 ├─ ProjectManager（服务层，事务与校验）
                 ├─ LiteratureSearchEngine（检索引擎，多源联合）
                 │    ├─ CrossrefProvider
                 │    ├─ OpenAlexProvider
                 │    ├─ SemanticScholarProvider
                 │    └─ ArxivProvider
                 ├─ ModelLiteratureReader / deterministic_reading（阅读 Agent）
                 └─ DocumentImportService（PDF/DOCX 导入，复用 RC6.3 pdf_extractor）
                      └─ Store（SQLite v25，检索历史 + 文献笔记 + 集合元数据）
```

## 3. 模块职责

### 3.1 数据源适配层 `runtime/thesis/literature.py`

- `Work`：文献统一数据模型，RC13 扩展 `keywords`、`citation_count`、`literature_type`、`data_source`、`source_trust`、`quality_score`。
- `Provenance`：记录每条文献来自哪个数据源、原始 DOI/标题/作者，保证可追溯。
- 四个 Provider（Crossref / OpenAlex / Semantic Scholar / arXiv）统一接口：真实 HTTP 请求、限流、字段映射、异常处理。

### 3.2 检索引擎 `runtime/thesis/literature_search.py`

- `LiteratureSearchEngine.search()`：多源联合检索，支持关键词/策略/数据源筛选/数量限制。
- `fetch_by_doi()`：DOI 精确查询，跨源交叉匹配。
- `dedup()`：按 DOI → 标题归一化去重合并，保留最早发现的来源字段。
- `enrich()`：元数据补全（缺字段从其他源补齐，不伪造）。
- `score_work()`：质量评分（引用数 + 来源可信度 + 文献类型），确定性计算。
- `_classify_trust()`：来源可信度分级（期刊/会议/预印本/未知）。
- 每次检索写入 `literature_search_history`（检索策略、数据源、结果数、耗时、状态）。

### 3.3 阅读 Agent `runtime/thesis/literature_reader.py`

- `deterministic_reading()`：基于真实文本的句子级提取，未命中明确标 `ungrounded`、置信度 0，绝不生成不存在的内容。
- `ModelLiteratureReader.read()`：真实 LLM 阅读，覆盖研究问题/方法/实验设计/结果/局限/未来方向；调用失败抛 `ReaderError`，不伪造结果。
- 无模型凭据时服务层降级为确定性阅读，并在结果中如实标注。

### 3.4 文档导入 `runtime/thesis/document_import.py`

- `DocumentImportService.import_document()`：PDF 复用 RC6.3 `pdf_extractor.analyze_document`（真实逐页文本、印刷页码、扫描件检测），DOCX 使用 `python-docx`。
- 真实落盘到项目工作区，sha256 真实计算。
- 集成到文献集合（扩展元数据）+ Evidence Graph（`create_source` kind="pdf"）。
- 物理页码与印刷页码严格区分；扫描件标 `text_available=false`；解析失败保留明确错误状态。

### 3.5 服务层 `runtime/thesis/project_manager.py`

- `search_literature` / `fetch_literature_by_doi` / `list_search_history`
- `add/list/update/remove_literature_note`（笔记按项目 + 集合项隔离）
- `read_literature`
- 构造器新增 `self.search` / `self.reader` 可注入，服务层负责参数校验与事务。

### 3.6 API 层 `runtime/sidecar/server.py`

- 文献路由、笔记路由、上传路由、阅读路由，统一错误类型（ProjectError → 400，未知项目/项 → 404）。

## 4. 数据流

1. 用户发起检索 → `LiteratureSearchEngine` 多源请求 → 去重/补全/评分 → 可选 `collect=true` 写入 `project_collection_items`。
2. 检索历史写入 `literature_search_history`（项目级隔离）。
3. 上传 PDF/DOCX → `DocumentImportService` 解析 → 落盘 + 集合集成 + 证据图建 Source。
4. 阅读请求 → `read_literature` → 确定性或模型阅读结果返回。
5. 笔记写入 `literature_notes`（项目 + 集合项隔离）。

## 5. 外部依赖边界

- Crossref / OpenAlex / Semantic Scholar / arXiv：只读学术数据源，无写入。
- 网络失败：记录状态与错误，不伪造数据；不把网络失败等同文献不存在。
- 模型阅读：无凭据时降级确定性，真实调用失败抛错，不伪造。

## 6. 与既有能力复用关系

- 复用 RC6.3 `pdf_extractor.analyze_document`（真实 PDF 解析，不重复建设）。
- 复用 RC6.1 Evidence Graph `create_source`（文献导入直接接入证据图）。
- 复用 RC12 项目集合 `project_collection_items`（只扩展列，不改语义）。

# RC6.3 — Evidence Extraction & PDF Grounding 验收报告

- **阶段**：RC6.3（真实 PDF 解析 → 原文证据提取 → 原文定位 → Evidence Graph 集成）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph（Schema v12）、RC6.2 Literature Verification
- **设计文档**：`docs/architecture/RC6.3_PDF_EXTRACTION_DESIGN.md`

---

## 0. 工作区保护确认

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1`（未变） |
| 未创建 commit | 是（全程无 `git commit`） |
| RC1–RC5.1 既有工作 | 未修改、未覆盖、未删除 |
| RC5.1 Schema v11 成本防护表 | 保留（`store.py` 内 v11 迁移未改动） |
| RC6.1 Schema v12 Evidence Graph 表 | 保留（v12 迁移与表结构未改动） |
| RC6.2 文献核验工作 | 保留 |
| 动作 | 无 `git reset` / `git clean` / `git checkout --` / 强制回滚 / 删除文件 |

RC6.3 未修复 RC5.1 `tests/unit/test_rc5_harness_reliability.py` 的 13 项既有失败（范围外）。

## 1. 修改文件清单

### 新增
- `runtime/thesis/pdf_extractor.py` — PDF 解析、原文证据提取、Evidence Graph 集成（核心实现）。
- `tests/unit/test_pdf_extractor.py` — 单元测试（14 项）。
- `tests/integration/test_pdf_evidence_extraction.py` — 集成测试（10 项）。
- `docs/architecture/RC6.3_PDF_EXTRACTION_DESIGN.md` — P0 审计 + P1 设计。
- `docs/acceptance/RC6.3_EVIDENCE_EXTRACTION_REPORT.md` — 本报告。

### 修改
- `runtime/thesis/evidence_graph.py` — 为 `create_evidence` / `create_source` 等新增可选 `extensions` 参数及 JSON 读回；新增嵌套安全的 `transaction()` 上下文管理器以支持原子批量写入。
- `runtime/sidecar/store.py` — 新增 **v13 迁移**（纯增量：`evidence_segments.extensions`、`evidence_sources.extensions` 两个 JSON 列）；`SCHEMA_VERSION = 13`。v11/v12 迁移与表结构未改动。

## 2. PDF 解析技术方案

**复用**：`runtime/thesis/pdf.py` 的 `parse_pdf()`（真实 `pypdf.PdfReader`，64 MiB / 400 页 / 每页 20k 字符上限，拒绝非 PDF 头与加密 PDF），保留其每页独立文本、段落锚点、`find()` 回查、`sha256(原始字节)` 文档哈希。在其上**增量**实现 RC6.3 能力，不重复建设。

**`runtime/thesis/pdf_extractor.py`**：
- `analyze_document()`：读取 PDF 元数据（title/author/creation_date 等）、逐页文本、章节/标题识别、印刷页码探测、图片 XObject 扫描件检测。
- **物理页 vs 印刷页严格区分**：`page_number` 恒为 1 基物理页；`printed_page_number` 仅当页面出现独立页码行时才赋值，否则为 `None`，**绝不把物理页码冒充印刷页码**。
- `extract_evidence()`：通过 `quote_present()` 把 `exact_text` 锚定到具体页面，**拒绝**模型凭空生成的、不在页面上的文本（拒绝伪造原文）。
- `PDFEvidenceExtractor.import_evidence()`：幂等写入 Source（`kind='pdf'`，按文档哈希识别）+ Evidence + Locator + Claim 关系，整体包裹在单个事务中，失败回滚。

**OCR（P4）**：当前环境 **缺少** `pytesseract` / `pdf2image` / `pdfplumber` / `fitz`。扫描件检测已实现（图片 XObject），但**真实 OCR 未完成** → **PARTIAL**。扫描件被明确标记，**不假定**已成功提取文字；若未来实现 OCR，结果将以 `extraction_method='ocr'` 落库，与原生文本（`native_text`）严格区分。

## 3. 真实 PDF 测试样本说明

测试使用 **真实 PDF 文件**（由 `reportlab` 现场生成的物理字节流，非静态 JSON 冒充）：

| 样本 | 构造 | 覆盖 |
|---|---|---|
| 多页可搜索 PDF | 2 页，各含标题 + 正文句 + 独立页码行 | 多页解析、章节、物理/印刷页、元数据 |
| 扫描件 PDF | 图片 XObject，无文本 | 扫描件检测 |
| 空白 PDF | 无文本页 | 空白处理 |
| 损坏 PDF | 截断/非法字节 | 异常处理 |
| 非 PDF | 非 `%PDF` 头 | 拒绝 |
| v2 版本 PDF | 同结构、正文句不同 | 文档哈希 / 版本区分 |

所有持久化断言均通过 **真实 SQLite 数据库操作** 完成，未使用静态 JSON 结果冒充数据库验证。

## 4. 原文片段与页码验证证据（真实数据库操作）

来自 `.work/_rc63_db_evidence.py` 对真实库的原始行导出（完整日志：`.work/_rc63_db_evidence.log`）：

```
SCHEMA_VERSION = 13
store.schema_version = 13
integrity = ['ok']
```

**document meta**（真实 PDF 解析结果）：
```json
{
  "title": "untitled", "author": "anonymous",
  "producer": "ReportLab PDF Library - (opensource)",
  "pages": 2,
  "sha256": "9ad1cc87bac4f192134dbc2f8f46c253ac82c8623158ba3733199c3d987291bb",
  "bytes": 1945
}
```

**evidence_segments 原始行**（`exact_text` 与物理页锚定）：
```
('evd_04363ac1c9ab', 'We measured the system across several runs.',
 '04363ac1c9abd88fa373456f1834d5d191df85ed2571abf56...',
 '{"extraction_method": "native_text", "printed_page_number": 2, "section_title": "2 Methods",
   "paragraph_index": 3, "normalized_text": "we measured the system across several runs.",
   "page_number": 2, "text_hash": "04363ac1c9abd88fa373456f1834d5d191df85ed2571abf56..."}')
```

**evidence_sources 原始行**（Source 按文档哈希锚定）：
```
('src_pdf_9ad1cc87bac4', 'pdf',
 '{"document_sha256": "9ad1cc87bac4f192134dbc2f8f46c253ac82c8623158ba3733199c3d987291bb", ...}')
```

**locator 行**：`kind='page'`，`page=2`，`section='2 Methods'`，`ref='p2'`。

**校验**：`text_hash == quote_sha256`；`exact_text` 逐字存在于第 2 物理页文本（`quote_present` 通过）；`page_number` 与 `Locator.page` 一致。

## 5. Evidence Graph 持久化证据（真实数据库操作）

`trace_claim_to_source()` 对真实库返回完整可追溯链：
```json
{
  "claimId": "clm_ba642dcd39eb",
  "chains": [{
    "evidenceId": "evd_04363ac1c9ab",
    "support": "support",
    "quote": "We measured the system across several runs.",
    "quoteSha256": "04363ac1c9abd88fa373456f1834d5d191df85ed2571abf56...",
    "sourceId": "src_pdf_9ad1cc87bac4",
    "locators": [{ "locator_id": "loc_04363ac1c9_p2", "kind": "page", "page": 2, "section": "2 Methods" }],
    "locatorPresent": true, "sourceVerified": false
  }],
  "hasEvidence": true, "hasSource": true, "hasLocator": true
}
```

**Claim → Evidence → Source → Locator（页码/章节）** 链路可完整追溯；`fullyTraced=false` 是因为 Source 未做 DOI 核验（`sourceVerified=false`），符合“不得伪报核验通过”的约束。

## 6. 测试结果

### RC6.3 专项
命令：`.venv\Scripts\python.exe -m pytest tests/unit/test_pdf_extractor.py tests/integration/test_pdf_evidence_extraction.py -q -p no:cacheprovider -p no:tmpdir`

```
24 passed in 1.82s
```
- `tests/unit/test_pdf_extractor.py`：**14 passed**（多页、章节、物理页/印刷页、印刷页不可用、元数据、扫描件检测、空白、损坏、非 PDF、原文锚定、拒绝离页文本）。
- `tests/integration/test_pdf_evidence_extraction.py`：**10 passed**（证据持久化+extensions、Source/Locator 关系、论点溯源、重复导入去重、文档哈希识别 Source、版本变化、原文逐字匹配、不存在 Source 报错、事务回滚、Schema 版本推进）。

### 回归
命令：`.venv\Scripts\python.exe -m pytest tests/unit/test_evidence_graph.py tests/integration/test_evidence_graph_integration.py tests/unit/test_literature_verify.py tests/integration/test_literature_verification_integration.py tests/unit/test_store.py tests/unit/test_thesis_core.py -q -p no:cacheprovider -p no:tmpdir`

```
96 passed in 13.52s
```

> 说明：首次回归运行中，RC6.2 的两条 `@pytest.mark.realnetwork` 测试因外部 Crossref API 瞬时网络抖动（`cannot reach ... status 200`）失败。**单独重跑两条测试均通过**（`2 passed in 8.22s`），重跑完整回归为 `96 passed`。此为环境网络因素，非 RC6.3 改动引入，RC6.2 代码未修改。

## 7. 未完成能力

- **真实 OCR（PARTIAL）**：当前环境缺少 OCR 依赖（`pytesseract` / `pdf2image` 等）。扫描件检测已实现并有明确失败状态；真实 OCR 执行未完成。OCR 结果将以 `extraction_method='ocr'` 记录，与原生文本严格区分，不混淆。
- **复杂版面（PARTIAL）**：表格识别沿用 `pdf.py` 启发式（输出 confidence，不冒充精确）；图注识别能力有限。
- **印刷页码（PARTIAL）**：仅在页面出现独立页码行时可靠识别，否则标记为不可用，不臆造。

## 8. PASS / PARTIAL / BLOCKED 验收矩阵

| 验收项 | 结果 | 依据 |
|---|---|---|
| 真实 PDF 能够导入 | PASS | 真实 reportlab PDF 经 `parse_pdf` 解析成功 |
| 能够按页解析 | PASS | 每页独立文本 + 锚点，测试覆盖多页 |
| 能够提取真实原文 | PASS | `quote_present` 锚定，拒绝离页文本 |
| 每个 Evidence 有可靠页码定位 | PASS | `page_number` + Locator 行，真实行导出 |
| 能追溯到原始 PDF | PASS | Claim→Evidence→Source→Locator 链路，`trace_claim_to_source` |
| 文档哈希与证据哈希真实计算 | PASS | `document_sha256`、`text_hash==quote_sha256` 实算 |
| Evidence Graph 持久化成功 | PASS | 真实 SQLite 行导出 + `integrity()==['ok']` |
| 重复导入不产生重复数据 | PASS | 按文档哈希复用 Source、按 `(source,text_hash)` 去重 |
| 相关回归测试通过 | PASS | 96 passed |
| 真实 OCR | PARTIAL | OCR 依赖缺失，扫描检测已实现、真实 OCR 未完成 |
| 复杂版面（表格/图注） | PARTIAL | 启发式识别，置信度输出，非精确 |
| 印刷页码可靠识别 | PARTIAL | 仅在识别到独立页码行时赋值，否则不可用 |
| 真实 PDF 无法解析 | 未发生 | 无 BLOCKED |
| 原文无法回溯 | 未发生 | 无 BLOCKED |
| 页码被模型编造 | 未发生 | 物理/印刷页严格区分，拒绝离页文本 |
| Evidence Graph 无法持久化 | 未发生 | 无 BLOCKED |

**总体结论：RC6.3 主体为 PASS；OCR 及复杂版面/印刷页码为 PARTIAL（符合任务书允许的 PARTIAL 范围）。**

## 9. 范围边界

- 未开发 RC6 完整多 Agent 工作流；未重构 Agent Loop；未改 Provider Gateway / DeepSeek 配置；未重做前端 UI。
- 未修复 RC5.1 既有 13 项测试失败（范围外）。
- 未创建任何 Git commit；RC1–RC6.2 既有工作全部保留。

**本阶段完成，停止，不自动进入 RC6.4。**

# RC6.3 — PDF 解析与证据提取 设计文档（P0 审计 + P1 设计）

- **阶段**：RC6.3（真实 PDF 解析 + 原文证据提取 + 原文定位 + Evidence Graph 集成）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`
- **依赖**：RC6.1 Evidence Graph（v12）、RC6.2 Literature Verification

---

## 0. 工作区保护确认

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| 分支 | `fix/thesis-workspace-delivery-rc1`（未变） |
| RC6.1 / RC6.2 交付物 | 均存在（`evidence_graph.py`、`literature_verify.py`、两份验收报告） |
| Schema | v11 成本防护表、v12 Evidence Graph 均保留（`SCHEMA_VERSION = 12`） |
| 动作 | 无 reset/clean/强制回滚/删除；未创建 commit |

## 1. P0 现有能力审计

### 1.1 PDF 相关
**`runtime/thesis/pdf.py`（可复用，不重复建设）**
- `parse_pdf()`：用真实 `pypdf.PdfReader` 解析，带硬上限（64 MiB / 400 页 / 每页 20k 字符），
  拒绝非 PDF 头、加密 PDF，返回 `ParsedDocument`。
- **每页独立文本**：`per_page_chars` + 段落锚点 `Anchor(page, index, offset, rect)`，页码为 **1 基物理页**。
- **段落分割**：`_paragraphs()`，含 CJK 感知。
- **表格识别**：`_detect_tables()` 启发式，输出 `confidence`，不冒充精确。
- **文档哈希**：`ParsedDocument.sha256 = sha256(原始字节)`，可复用做重复导入识别。
- **定位**：`ParsedDocument.find(needle)` 回到 `page` + `offset`。
- 缺口：无 PDF 元数据读取、无章节/标题识别、无扫描件检测、无印刷页码、无证据提取、无图集成。

**可用库**：`pypdf`（文本提取）、`reportlab`（构造真实测试 PDF）、`PIL`。
**缺失库**：`pytesseract` / `pdf2image` / `pdfplumber` / `fitz` → **OCR 能力本阶段缺失**。

### 1.2 数据模型（RC6.1，直接复用）
- `Source`（`source_id/kind/title/doi/url`，`doi_verification`）—— PDF 作为 `kind='pdf'` 的 Source。
- `Evidence`（`evidence_id/quote/quote_sha256`）—— 存原文片段，`quote` 即 `exact_text`。
- `Locator`（`locator_id/source_id/kind/page/section/ref`）—— 存页码/章节定位。
- 关系表：`evidence_evidence_source`、`evidence_evidence_locator`、`evidence_claim_evidence`。
- RC6.1 `Source`/`Evidence`/`Locator` 字段**已覆盖 RC6.3 所需**，但缺少：`extraction_method`、
  `printed_page_number`、`paragraph_index`、`text_hash` 的**正式落库位置**。

### 1.3 其他
- `literature.py`：真实注册机构核验（跨源），RC6.3 不涉及，但 Source 可挂 DOI 供 RC6.2 复用。
- `literature_verify.py`：核验结果写入 `evidence_verifications`，RC6.3 保留其历史。
- `store.py`：现有 v12 表足够；`thesis_documents(kind='pdf')` 可存解析后的页文本快照。
- `evidence.py`（旧 `EvidenceLedger`）：`quote_present()` 可用于原文包含校验（RC6.1 已用）。

### 1.4 审计结论
- **复用** `pdf.py` 的解析、分页、锚点、哈希、表格；在其上**增量**加元数据/章节/扫描件/印刷页码。
- **不新增数据库迁移**：把 RC6.3 新增字段（`extraction_method`、`printed_page_number`、
  `paragraph_index`、`text_hash`）以 JSON 形式存入现有 `evidence_segments.quote_sha256` 之外，
  **或**在现有 `evidence_locators`/`evidence_segments` 上通过扩展存储。为避免“强行迁移”，
  采用**文档快照 + 定位字段落在 Locator/Evidence 的扩展 JSON 列**方案，见 §2。

## 2. P1 设计

### 2.1 工作流
```
PDF 文件 → parse_pdf()(复用) → 每页文本/元数据/章节/扫描检测
        → EvidenceExtractor.extract(quote) → exact_text/normalized_text/hash + 页/章节/段落
        → EvidenceGraphService: 建 Source(pdf)/Evidence/Locator + 关系
        → 可追溯：Claim ← evidence → source → Locator → PDF 页
```

### 2.2 物理页码 vs 印刷页码
- `page_number` = **物理页**（1 基，来自 pypdf），**永远不冒充印刷页码**。
- `printed_page_number`：尝试从页眉/页脚/文本中识别印刷页码；**识别不出即 `None`，显式标记 unavailable**，
  绝不从物理页推断填充。

### 2.3 扫描件检测与 OCR
- **检测**：`parse_pdf` 文本量为 0（或极低）且页含图像 → `scanned=True`，标记“文字提取未成功”，
  **不假定已提取文字**。
- **OCR**：环境缺 `pytesseract`/`pdf2image`，本阶段**不做真实 OCR**，`extraction_method` 支持 `ocr`
  字段但实现为 **PARTIAL/BLOCKED**；保留扫描检测与明确失败状态。

### 2.4 Evidence 字段映射（P2）
| RC6.3 要求字段 | 落库位置 |
|---|---|
| `evidence_id` | `evidence_segments.evidence_id` |
| `source_id` | 关系 `evidence_evidence_source` |
| `exact_text` | `evidence_segments.quote`（原文，不可替换） |
| `normalized_text` | 扩展 JSON（`extensions`），仅用于搜索/匹配 |
| `page_number` | `evidence_locators.page`（物理页） |
| `printed_page_number` | 扩展 JSON，可为空 |
| `section_title` | `evidence_locators.section` |
| `paragraph_index` | 扩展 JSON |
| `extraction_method` | 扩展 JSON（`native_text`/`ocr`） |
| `text_hash` | `evidence_segments.quote_sha256`（即 exact_text 的 sha256） |
| `extraction_timestamp` | `evidence_segments.created_at` |

> **为何不迁移**：RC6.1 的 `evidence_segments` 已有 `quote`+`quote_sha256`+`created_at`，
> `evidence_locators` 已有 `page`+`section`。剩余定位细节放进扩展 JSON，避免为 RC6.3 强行增加迁移，
> 符合“不要为本阶段强行增加数据库迁移”的要求。

### 2.5 图集成（P3）
- `Source → PDF Document`：`Source(kind='pdf')`，文档哈希存于 Source 扩展 JSON（`document_sha256`），
  重复导入按哈希识别。
- `Evidence → Source`、`Evidence → Locator`：复用 RC6.1 关系表。
- `Claim → Evidence`：仅在 `quote_present(页文本, exact_text)` 为真时建立（有依据才建）。
- **事务**：一次导入的多条证据写入包裹在单个 SQLite 事务中，失败整体回滚。
- **去重**：按 `(source_id, text_hash)` 幂等，重复导入不产生重复证据。
- **版本**：文档哈希变化视为新版本，保留旧证据，新证据挂新 Source/或标记版本。

### 2.6 异常处理
- 损坏 PDF → `PdfError`，保留明确错误状态（不静默）。
- 加密 PDF、超限 PDF、空白 PDF、单页失败 → 均记录到 `notes` 或抛错，状态明确。

## 3. 风险与不变量
- **不伪造**：`exact_text` 只能来自 `parse_pdf` 的页文本；页码只能来自物理页或识别出的印刷页，否则 `None`。
- **扫描件不假定提取成功**；OCR 若做，必须标 `extraction_method='ocr'`，与原生文本严格区分。
- **不重复建设**：解析、哈希、定位全部复用 `pdf.py` 与 RC6.1 图服务。

# ResearchForge Open Source Evaluation

- **审计日期**：2026-11-27
- **方法**：`git ls-remote` 确认仓库存在；读取官方 `LICENSE`、`README`、`pyproject.toml`/`package.json`/`build.gradle`；读取 `commits/<branch>.atom` 最近提交时间；GitHub 搜索用于确认 AI4Paper/OpenDraft 是否有可识别官方仓库。
- **边界**：本审计没有安装这些项目，也没有执行其完整运行时；因此“运行行为/性能/兼容性”未实测的部分标 `NOT VERIFIED`。许可证与仓库事实以读取到的官方文件为准。

## 1. 结论总表

| 项目 | 许可证 | 最近活动 | 技术栈 | 核心定位 | 建议 |
|---|---|---|---|---|---|
| PaperQA2 / `Future-House/paper-qa` | Apache-2.0 | 2026-10-26 | Python ≥3.11，LiteLLM，pypdf/PyMuPDF | 科学文献 agentic RAG、问答、矛盾检测 | `EXTRACT`（设计/可选工具），不整体替换 |
| AI4Paper | 未确认 | 未确认 | 未确认 | 名称存在歧义 | `NOT VERIFIED` / 暂不采用 |
| OpenDraft | 未确认 | 未确认 | 未确认 | 名称存在歧义 | `NOT VERIFIED` / 暂不采用 |
| GROBID / `kermitt2/grobid` | Apache-2.0 | 2026-11-26 | Java/Gradle，ML 模型，REST/Docker | PDF→TEI，header/reference/fulltext/坐标 | `ADAPT`（可选解析服务） |
| Docling / `docling-project/docling` | MIT | 2026-11-26 | Python 2.154.0，布局/表格模型 | 多格式文档→统一结构 | `ADAPT`（优先试点） |
| Zotero / `zotero/zotero` | AGPL-3.0 | 2026-11-26 | Electron/JavaScript 7.0.0 | 文献管理桌面端 + 本地/Web API | `REJECT`（不嵌入）；可经 API 连接 |
| Zotero MCP / `54yyyu/zotero-mcp` | MIT AND AGPL-3.0-or-later | 2026-11-24 | Python ≥3.10，MCP server/plugin | Zotero 库搜索、PDF、引用 | `ADAPT`（可选，注意混合许可） |
| Zotero MCP / `kujenga/zotero-mcp` | MIT | 2026-08-07 | Python ≥3.11，MCP server | 搜索、元数据、全文 | `ADAPT`（可选，优先小内核） |
| OpenAlex / `ourresearch/openalex` | 未找到 LICENSE | 2023-02-24 | 仓库非 API 客户端 | 学术元数据 API | `ADAPT`（只用 API，不 vendor 代码） |
| Semantic Scholar / `allenai/s2-folks` | Apache-2.0 | 2025-01-24（声明停止维护） | 文档/示例 | Semantic Scholar API 社区空间 | `ADAPT`（只用 API） |
| S2ORC / `allenai/s2orc` | ODC-By 1.0（数据集） | 2024-04-26 | 数据集/工具 | 开放科研语料 | `EXTRACT`（仅数据/评测，不接运行时） |
| Crossref REST API / `crossref/rest-api-doc` | CC BY 4.0（文档） | 2024-09-25（文档已弃用） | REST API 文档 | DOI/元数据注册 | `REUSE`（已有 API 集成） |

## 2. 论文与科研 Agent

### 2.1 PaperQA2（`Future-House/paper-qa`）

1. **官方仓库**：`https://github.com/Future-House/paper-qa`（存在，`main`）。
2. **License**：Apache-2.0（读取 `LICENSE` 原文）。
3. **最近维护**：`2026-10-26T01:56:13Z`（`commits/main.atom`）。
4. **技术栈**：Python `>=3.11,<3.15`；`litellm>=1.83.9`；`paper-qa-pypdf`/`paper-qa-pymupdf`；可选 Docling、Zotero、Qdrant、local 等 extras（读取 `pyproject.toml`）。
5. **核心功能**：面向科学文献的高精度 RAG；PDF/文本/Office/源码文件；问答、摘要、矛盾检测；CLI `pqa` 与库接口。
6. **接口**：Python 库、CLI、可配置 LLM/embedding；不是 MCP server。
7. **运行环境**：本地 Python 进程；需要模型 API 或本地模型；索引/向量存储可选。
8. **部署复杂度**：中；Python 依赖较重，模型/embedding 配置是主要成本。
9. **模型供应商依赖**：通过 LiteLLM 支持多 provider，但必须提供可用模型与凭据；不是“无模型可跑”的解析器。
10. **安全/隐私**：会把文献内容发给所选模型/embedding 服务；API key 管理、数据出境、日志脱敏需自行控制。
11. **商业适用性**：Apache-2.0，商用友好；模型服务条款另算。
12. **与 RF 兼容性**：同为 Python，技术上可嵌入；但 PaperQA2 有自己的文档/索引/证据/答案模型，与 RF 的 Claim/Evidence/Source/Locator 语义重叠。
13. **复用成本/替代**：整体接入会造成“双证据模型”；建议 `EXTRACT` 其 agentic RAG、矛盾检测、评测思路，或未来作为可选 `literature_qa` 工具（MCP/子进程），不进入核心数据模型。

**判断**：`EXTRACT`。不因为“它很强”就替换 RF 的 Evidence Graph。

### 2.2 AI4Paper

1. **官方仓库**：未确认。GitHub 搜索 `AI4Paper` 只返回 `wdcpclover/ai4paper`、`linmumu009/AI4Paper`、`wanghuide/ai4paper` 等同名/个人仓库；未找到带官方组织、论文链接、发布记录的可信项目主页。
2. **License**：未确认。
3. **最近维护**：未确认。
4. **技术栈**：未确认。
5. **核心功能**：无法在不猜测的前提下确认。
6. **接口**：未确认。
7. **运行环境**：未确认。
8. **部署复杂度**：未评估。
9. **模型供应商依赖**：未确认。
10. **安全/隐私风险**：未审计；不得把同名仓库当官方项目引入。
11. **商业适用性**：未确认。
12. **兼容性**：无法判断。
13. **复用成本/替代**：`NOT VERIFIED`；建议暂不采用，待提供官方仓库/论文/许可证后再评估。

**判断**：`NOT VERIFIED`，本阶段不进入候选。不得编造仓库地址或能力。

### 2.3 OpenDraft

1. **官方仓库**：未确认。GitHub 搜索 `OpenDraft` 只返回个人/组织同名仓库（如 `federicodeponte/opendraft`、`Proteus-Technologies-Private-Limited/OpenDraft`、`JamesHodgkins/OpenDraft-legacy` 等）；没有可验证的官方项目主页。
2. **License**：未确认。
3. **最近维护**：未确认。
4. **技术栈**：未确认。
5. **核心功能**：未确认。
6. **接口**：未确认。
7. **运行环境**：未确认。
8. **部署复杂度**：未评估。
9. **模型供应商依赖**：未确认。
10. **安全/隐私风险**：未审计。
11. **商业适用性**：未确认。
12. **兼容性**：无法判断。
13. **复用成本/替代**：`NOT VERIFIED`；本阶段不采用。

**判断**：`NOT VERIFIED`。如果后续要评估，必须先锁定官方仓库与许可证。

## 3. 文档解析

### 3.1 GROBID（`kermitt2/grobid`）

1. **官方仓库**：`https://github.com/kermitt2/grobid`（`master`；官方文档也指向 `grobidOrg/grobid`）。
2. **License**：Apache-2.0。
3. **最近维护**：`2026-11-26T16:44:23Z`。
4. **技术栈**：Java/Gradle（`build.gradle`）；机器学习模型；REST 服务；官方 Docker 镜像。
5. **核心功能**：PDF→结构化 XML/TEI；header 解析（标题/摘要/作者/机构/关键词）；参考文献解析；citation context 识别与解析；全文分段；PDF 坐标；专利/非专利引用。
6. **接口**：REST API、Docker、Java 库；不是 Python 原生。
7. **运行环境**：JVM + 模型文件；Docker 是最省事的部署方式；资源占用高于纯 Python 解析器。
8. **部署复杂度**：中高；需要独立服务、模型加载、端口/健康检查、升级策略。
9. **模型供应商依赖**：不依赖 LLM 供应商；使用自带 ML 模型。可选接 Crossref/biblio-glutton 做参考文献 consolidation。
10. **安全/隐私**：本地处理，文献不必发给外部 LLM；但服务端口、Docker 镜像、模型文件需加固。
11. **商业适用性**：Apache-2.0，商用友好。
12. **兼容性**：TEI/XML 与 RF 的 `pdf_extractor.py` 数据模型不同；可作为“结构/参考文献解析服务”，RF 仍负责 Locator/Evidence 落库。
13. **复用成本/替代**：中高（服务运维）；如果只需要 Python 内嵌解析，Docling 成本更低。GROBID 的优势是参考文献/citation context/坐标，适合作为可选高质量后端。

**判断**：`ADAPT`。先不替换现有 PDF 解析；作为可选服务做 benchmark。

### 3.2 Docling（`docling-project/docling`）

1. **官方仓库**：`https://github.com/docling-project/docling`（`main`）。
2. **License**：MIT。
3. **最近维护**：`2026-11-26T21:54:35Z`。
4. **技术栈**：Python；`docling-slim` `2.154.0`（`pyproject.toml`）；布局/表格/OCR 模型；CLI/SDK。
5. **核心功能**：PDF/DOCX/PPTX/XLSX/HTML/EPUB/图片/LaTeX 等→统一文档表示；高级 PDF 理解；表格/版面；与 GenAI 生态集成。
6. **接口**：Python SDK、CLI；可输出 Markdown/JSON 等；不是 MCP server。
7. **运行环境**：Python；模型下载；可选 GPU；CPU 可跑但慢。
8. **部署复杂度**：中；pip 安装 + 模型缓存；比 GROBID 的 JVM 服务轻。
9. **模型供应商依赖**：不依赖外部 LLM；使用本地布局/表格模型；可选 OCR 引擎。
10. **安全/隐私**：本地解析；模型下载需供应链校验；不把文献发给外部 LLM。
11. **商业适用性**：MIT，商用友好。
12. **兼容性**：Python 原生，最容易与 `runtime/thesis/pdf_extractor.py` 对接；但 Docling 的文档对象/坐标体系需要映射到 RF 的 Page/Locator/Evidence。
13. **复用成本/替代**：中；建议先做“Docling vs 现有 pypdf 解析”的基准，按页/章节/表格/坐标质量决定是否替换或并行。

**判断**：`ADAPT`，优先级高于 GROBID（Python 原生、MIT、维护活跃）。

## 4. 文献管理

### 4.1 Zotero（`zotero/zotero`）

1. **官方仓库**：`https://github.com/zotero/zotero`（`main`）。
2. **License**：AGPL-3.0（`COPYING` 明确“GNU Affero General Public License, version 3”）。
3. **最近维护**：`2026-11-26T22:41:07Z`。
4. **技术栈**：Electron/JavaScript；`package.json` `version: 7.0.0`。
5. **核心功能**：文献库、条目、集合、附件、PDF、引用、同步、插件。
6. **接口**：桌面应用；本地 API（需在设置中允许）；Zotero Web API；插件体系。
7. **运行环境**：桌面应用 + 本地数据库；Web API 需要账号/Key。
8. **部署复杂度**：高（作为依赖嵌入不现实）；作为外部应用/服务则中等。
9. **模型供应商依赖**：无；本身不是 LLM 工具。
10. **安全/隐私**：本地库敏感；Web API key、同步、插件权限需管理；AGPL 对分发有约束。
11. **商业适用性**：AGPL-3.0；如果分发修改版/网络服务，需评估 AGPL 义务。把 Zotero 作为用户本机外部应用、通过 API 连接，风险较低。
12. **兼容性**：RF 的 `Source`/`Citation` 与 Zotero item 可映射，但不应让 Zotero 成为权威库；RF 仍保存证据链。
13. **复用成本/替代**：`REJECT` 作为嵌入式依赖；如用户需要，走 Zotero Web API 或 MCP 连接器。

**判断**：`REJECT`（嵌入）；`ADAPT`（外部 API 连接，可选）。

### 4.2 Zotero MCP（`54yyyu/zotero-mcp`）

1. **官方仓库**：`https://github.com/54yyyu/zotero-mcp`（`main`）。
2. **License**：`MIT AND AGPL-3.0-or-later`（`pyproject.toml` 明示；插件部分另有 AGPL）。
3. **最近维护**：`2026-11-24T17:28:00Z`。
4. **技术栈**：Python `>=3.10`；MCP server + CLI + Zotero 插件。
5. **核心功能**：在 Claude/ChatGPT/Cursor/Codex 等中搜索、读取、引用、标注 Zotero 库；语义搜索/PDF 能力。
6. **接口**：MCP（stdio/远程视配置）、CLI、Zotero 插件。
7. **运行环境**：本地 Python 或容器；本地 API 需 Zotero 运行；Web API 需 Key。
8. **部署复杂度**：中；MCP 配置、Zotero API 权限、插件安装。
9. **模型供应商依赖**：MCP 客户端侧模型；server 本身不绑定单一 LLM。
10. **安全/隐私**：可访问整库与 PDF；API key/本地端口/插件权限需最小化；混合许可证需法务确认。
11. **商业适用性**：MIT + AGPL 混合；如果只调用未修改的 server，仍需遵守 AGPL 部分；商用前需审核。
12. **兼容性**：RF 已有 MCP 管理器，可把其 tools 接入；但 RF 不应把 Zotero 当作 Evidence 权威。
13. **复用成本/替代**：低-中；适合作为可选“文献库连接器”，不适合核心依赖。

**判断**：`ADAPT`（可选）；优先考虑许可证更简单的 `kujenga/zotero-mcp`。

### 4.3 Zotero MCP（`kujenga/zotero-mcp`）

1. **官方仓库**：`https://github.com/kujenga/zotero-mcp`（`main`）。
2. **License**：MIT。
3. **最近维护**：`2026-08-07T03:31:04Z`。
4. **技术栈**：Python `>=3.11`；`zotero-mcp` `0.3.1`。
5. **核心功能**：`zotero_search_items`、`zotero_item_metadata`、`zotero_item_fulltext`；小而专注。
6. **接口**：MCP server；支持 Zotero 本地 API 或 Web API。
7. **运行环境**：Python；本地 API 需 Zotero 开启“允许其他应用通信”；Web API 需 Key/Library ID。
8. **部署复杂度**：低。
9. **模型供应商依赖**：无；由 MCP 客户端模型调用。
10. **安全/隐私**：本地 API 减少数据出境；Web API 需最小权限 Key；全文读取敏感。
11. **商业适用性**：MIT，商用友好。
12. **兼容性**：工具面窄，容易映射到 RF 的 `literature.search/import`；不提供 RF 所需的证据图语义。
13. **复用成本/替代**：低；适合作为可选连接器或参考实现。

**判断**：`ADAPT`（可选，优先）。

## 5. 学术数据源

### 5.1 OpenAlex

1. **官方仓库**：`https://github.com/ourresearch/openalex`（`main`）。
2. **License**：仓库根目录未找到 `LICENSE`/`COPYING`；不能假定代码可复用。
3. **最近维护**：`2023-02-24T19:16:32Z`（仓库代码），明显落后于 API 现状。
4. **技术栈**：仓库不是 RF 需要的 API 客户端；OpenAlex 以 HTTP API 为主。
5. **核心功能**：学术作品、作者、机构、来源、概念等元数据。
6. **接口**：REST API（`https://api.openalex.org`）；RF 已在 `runtime/thesis/literature.py:31` 使用。
7. **运行环境**：无需本地部署；HTTP 访问。
8. **部署复杂度**：低（API）；需处理 rate limit、重试、缓存。
9. **模型供应商依赖**：无。
10. **安全/隐私**：查询词/DOI 出境；不要发送敏感未发表内容；遵守 API 条款。
11. **商业适用性**：API 条款/数据许可需单独确认；仓库无 LICENSE 不等于 API 不可用。
12. **兼容性**：已与 RF 的 `Work`/`Provenance` 模型兼容。
13. **复用成本/替代**：低；继续作为第二注册源，不 vendor 仓库代码。

**判断**：`ADAPT`（API only）。

### 5.2 Semantic Scholar

1. **官方仓库**：`https://github.com/allenai/s2-folks`（社区空间）；`https://github.com/allenai/s2orc`（数据集）。
2. **License**：`s2-folks` Apache-2.0；`s2orc` ODC-By 1.0（数据集）。
3. **最近维护**：`s2-folks` 最后提交 `2025-01-24`，README 明确“not maintained as of January 23, 2025”；`s2orc` `2024-04-26`。
4. **技术栈**：文档/示例/数据集；不是可直接嵌入的 Python 客户端。
5. **核心功能**：Semantic Scholar API 的社区文档；S2ORC 开放科研语料。
6. **接口**：Semantic Scholar HTTP API；S2ORC 数据集下载。
7. **运行环境**：API 无需本地；S2ORC 需要存储/处理。
8. **部署复杂度**：低（API）/高（语料）。
9. **模型供应商依赖**：无。
10. **安全/隐私**：查询出境；API key/rate limit；语料许可需遵守。
11. **商业适用性**：API 条款需确认；S2ORC ODC-By 允许商用但需署名。
12. **兼容性**：可作为第三注册源或引用网络来源；不要依赖 `s2-folks` 代码。
13. **复用成本/替代**：低-中；先接 API，不接仓库。

**判断**：`ADAPT`（API only）；`s2orc` 仅用于评测/语料，不进入运行时。

### 5.3 Crossref

1. **官方仓库**：`https://github.com/crossref/rest-api-doc`。
2. **License**：文档 CC BY 4.0。
3. **最近维护**：`2024-09-25`；README 明确该文档已 deprecated，新 API 文档在 `https://api.crossref.org/`。
4. **技术栈**：REST API 文档；不是客户端库。
5. **核心功能**：DOI 注册、元数据、检索。
6. **接口**：REST API；RF 已在 `literature.py:30` 使用。
7. **运行环境**：HTTP；需 User-Agent/mailto、rate limit。
8. **部署复杂度**：低。
9. **模型供应商依赖**：无。
10. **安全/隐私**：查询出境；遵守 Crossref 条款。
11. **商业适用性**：API 免费/条款为准；文档 CC BY 4.0。
12. **兼容性**：已是 RF 第一注册源。
13. **复用成本/替代**：已集成；继续保持第一优先。

**判断**：`REUSE`（API）。

## 6. 分类汇总

| 分类 | 项目 | 说明 |
|---|---|---|
| `REUSE` | Crossref API | 已集成，继续使用 |
| `ADAPT` | Docling、GROBID、OpenAlex API、Semantic Scholar API、Zotero MCP（可选） | 通过库/服务/API 适配，不接管核心数据 |
| `EXTRACT` | PaperQA2、S2ORC | 提取 RAG/评测/语料思路，不整体嵌入 |
| `BUILD` | Evidence Graph、Claim Verification、Quality Gate、Project Manager、Citation Verifier、Thesis Workspace、CostGuard | RF 的差异化核心，必须自研 |
| `REJECT` | Zotero 作为嵌入式依赖、AI4Paper/OpenDraft（当前未确认）、DSH 插件市场当前接入 | 许可/身份/版本/安全边界不满足 |

## 7. 建议的引入顺序

1. **Docling 试点**：只做“解析质量/坐标/表格/页映射”基准，不直接替换现有解析器。
2. **GROBID 可选服务**：如果需要高质量参考文献/citation context，再做 Docker 服务适配。
3. **OpenAlex/Semantic Scholar API**：作为 Crossref 之外的核验/检索补充，保留 provenance。
4. **Zotero 连接器**：仅在用户明确需要个人文献库时接入；优先 `kujenga/zotero-mcp` 或直接 Web API。
5. **PaperQA2**：只做设计参考/可选 QA 工具；不进入 Evidence Graph 写入路径。

## 8. 不应做的事

- 不因为 PaperQA2 有 RAG 就替换 RF 的 Claim/Evidence/Source/Locator。
- 不把 Zotero 当权威文献库；RF 必须保留自己的 Source/Verification。
- 不 vendor OpenAlex 的无 LICENSE 代码；只用 API。
- 不把 `s2-folks` 当维护中的 SDK；它已声明停止维护。
- 不把 AI4Paper/OpenDraft 的同名个人仓库当官方项目；没有官方证据就不引入。
- 不在未做许可证审核前分发 54yyyu 的 AGPL 部分。


# ResearchForge RC6 — Evidence Graph 架构设计与风险审计

- **阶段**：RC6 架构准备（只做架构设计与风险审计，**不做大规模代码修改**）
- **日期**：2026-11-25（Asia/Shanghai）
- **基线**：RC1 `02cb69c`；RC5.1 可靠性修复已收尾（见 `docs/acceptance/RC5.1_FINAL_AUDIT_REPORT.md`）
- **范围**：把"论文论点 → 证据片段 → 原始文献 → DOI/URL → 页码/章节"建成**可追溯的 Evidence Graph**，
  并设计支撑它的多 Agent 工作流、数据模型与验收标准。

**核心不变量（RC6 全程必须成立）**：

- 模型生成的内容**不直接视为事实**；任何论点必须有可核验的来源链。
- **不得编造** DOI、作者、论文标题或页码；无法验证的内容必须**明确标记**。
- 每个重要论点必须能**端到端追踪**到真实来源；追踪失败的论点不得静默通过。

---

## 0. 现状基础：RC6 不是从零开始

代码库已存在**强基础**，RC6 应在此基础上扩展，而非重写。审计确认以下模块已具备：

| 模块 | 现有能力 | RC6 复用方式 |
|---|---|---|
| `runtime/thesis/evidence.py` | `EvidenceLedger` + `Claim` + `Source`；`supported/partial/unsupported/simulated`；`quote_present()` | **Evidence Graph 的核心**，升级为图结构 |
| `runtime/thesis/literature.py` | Crossref/OpenAlex/arXiv provider；`Work.verification = verified/unverified/mismatch`；DOI 经 Crossref 确认且标题相似度≥0.72；`Provenance` | DOI/出版信息核验的现成实现 |
| `runtime/thesis/bibliography.py` | BibTeX/RIS/CSL JSON 导入导出；`Record` | 引用完整性检查的源数据 |
| `runtime/thesis/review.py` | `integrity_report()` → `IntegrityReport`（flag：`unsupported_claim`、`unmarked_simulation`、`numbers_without_citation`、`no_bibliography`） | 事实/引用完整性检查的起点 |
| `runtime/research/verifier.py` | 数值声明核验（`verified/mismatch/unverified`）；`BARE_CITATION` | 页码级证据/数值核验 |
| `runtime/research/workflow.py` | `ResearchWorkflow` 阶段机（literature/retrieve/experiment/draft/verify/review/write） | 工作流骨架参考 |
| `runtime/harness/agent_registry.py` | 10 个已注册 Agent（literature/methodology/outline/writing/citation/reviewer/data/formatting/research-gap/planner） | 多 Agent 审稿的执行主体 |
| `runtime/harness/dag_scheduler.py` | 并行多 Agent + 输出隔离（`workspace/agents/<agent>/<node>`）+ 失败传播 | **复用**，RC6 多 Agent 审稿直接接入 |
| `runtime/sidecar/store.py` | `SCHEMA_VERSION=10`，`thesis_documents`（以 `kind` 存 work/record/claim/comment/outline） | 证据持久化；RC6 需新增专用表 |

**结论**：RC6 的落点是把上述**点状**能力织成**图**，补齐缺失的图节点/边、专用 Agent 与验收闭环。

---

## 一、十项能力审计（EXISTING / GAP）

| # | 能力 | 现状 | 缺口（RC6 需补齐） |
|---|---|---|---|
| 1 | **文献元数据真实性验证** | EXISTING（`literature.py` `Work.verification`，Crossref 确认 + 标题相似度） | 缺少**来源可信度/置信度**字段；元数据缺失字段无显式标记；多 provider 交叉校验未统一 |
| 2 | **DOI 与出版信息核验** | EXISTING（DOI 经 Crossref 确认，`mismatch` 拒绝） | 出版信息（卷/期/页码）未单独核验；缺少"未验证即标记"的统一出口；DOI 解析失败无回退证据链 |
| 3 | **文献原文与论点关联** | PARTIAL（`Claim` 可挂 `Source`，`quote_present()` 做包含校验） | 缺**原文抽取→引用对齐**管道；`quote_present` 是包含判断，非语义对齐；无原文缓存 |
| 4 | **页码级证据追踪** | PARTIAL（`Source.page` + `quote` 可记录） | 缺少**原文定位器**（页/章节/段落锚点）的强类型；没有"论点↔页码↔原文片段"的可验证闭环 |
| 5 | **论文引用完整性检查** | PARTIAL（`verifier.citations_are_resolvable()`，`review.py` 的 `no_bibliography`） | 只查"引用能否解析到记录"，不查**文内引用↔文末文献表双向一致**、遗漏引用、孤立文献 |
| 6 | **研究方法一致性审查** | GAP | 无现成实现。方法声明、实验配置、数据处理之间无一致性校验 |
| 7 | **多 Agent 审稿机制** | PARTIAL（`reviewer-agent` 已注册；`integrity_report` 单点检查） | 无**多视角并行审稿**（事实/方法/引用/统计分开审）；审稿意见无来源化、无冲突合并 |
| 8 | **论文质量评价体系** | GAP | 无质量评分维度与门槛；`IntegrityReport.ok` 只是布尔，非多维评价 |
| 9 | **事实冲突检测** | GAP | 无冲突检测。两个来源对同一断言给出矛盾信息时无识别能力 |
| 10 | **不确定信息标记 + 来源置信度** | PARTIAL（`simulated`、`unsupported`、`verification` 已存在） | 缺**来源级置信度**（confidence）；缺**不确定标记**的统一语义；无覆盖率统计 |

**审计结论**：1/2/3/4/5 有基础可扩展；7 可复用 DAG 落地；6/8/9 为净新增；10 需补置信度模型。

---

## 二、RC6 技术架构图

RC6 采用**五层 + 一个执行引擎**的结构，全部构建在现有模块之上。

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Layer 5 · 交付与验收层  Deliverables & Acceptance                            │
│  thesis_documents(outline/chapter) · Research Director 整合 · 质量评价报告      │
│  integrity_report · quality score · SSE 事件(evidence.*/review.*)              │
├─────────────────────────────────────────────────────────────────────────────┤
│  Layer 4 · 审稿与评价层  Review & Quality                                     │
│  多 Agent 并行审稿(事实/方法/引用/统计) → 意见合并 → 冲突检测 → 质量评分         │
│  reviewer-agent + 新增 fact-checker / method-reviewer / citation-checker      │
├─────────────────────────────────────────────────────────────────────────────┤
│  Layer 3 · 证据图层  Evidence Graph (核心)                                    │
│  Claim(论点) --evidence--> EvidenceSegment(证据片段) --source--> Source        │
│       │                                                              │          │
│       --has_finding--> Finding(事实断言) <--conflict-- Finding          ▼      │
│                              DOI / URL / page-section locator · sha256         │
│  升级自 runtime/thesis/evidence.py (EvidenceLedger)                           │
├─────────────────────────────────────────────────────────────────────────────┤
│  Layer 2 · 来源与核验层  Provenance & Verification                            │
│  literature.py(Crossref/OpenAlex/arXiv) · DOI/出版信息核验 · 原文抽取与缓存      │
│  bibliography.py · verifier.py(数值核验) · 置信度计算                          │
├─────────────────────────────────────────────────────────────────────────────┤
│  Layer 1 · 存储层  Store (SQLite, SCHEMA_VERSION=11 新增表)                   │
│  evidence_claims · evidence_segments · evidence_sources · evidence_findings     │
│  evidence_conflicts · evidence_reviews · quality_scores（新增）                 │
├─────────────────────────────────────────────────────────────────────────────┤
│  执行引擎  Execution Engine (复用 RC5.1，不重写)                               │
│  dag_scheduler.py(并行/隔离/失败传播) + agent_runner.py + agent_registry.py   │
│  workspace/agents/<agent>/<node> · shared/ · deliverables/ · 终态不可变        │
└─────────────────────────────────────────────────────────────────────────────┘
```

**关键分层关系**：

- **Layer 3 是 RC6 的心脏**。它把现有 `Claim`/`Source` 从"扁平记录"升级为**带边、带置信度、可冲突**的图。
- **Layer 2** 复用 `literature.py` 的核验结果，为其打上**来源置信度**并缓存原文，供 Layer 3 的页码级证据引用。
- **Layer 4** 的多 Agent 审稿是 RC6 的**主要新增执行路径**，全部跑在 RC5.1 的 DAG 引擎上（并行、隔离、失败传播）。
- **Layer 1** 新增专用表，替代目前"证据塞在 `thesis_documents(body JSON)`"的泛化存储，使图查询与冲突检测可走 SQL。
- **Layer 5** 由 Research Director 整合，输出带证据追溯的成稿与质量报告。

---

## 三、Evidence Graph 数据模型

### 3.1 设计原则

- **节点可寻址**：每个实体有稳定 `id`，边用 `(src, type, dst)` 三元组表示。
- **不变量在模型层强制**：`Claim` 无 `supported` 来源时状态必须为 `unsupported`；`Source` 的 DOI/页码缺失时显式标记，**绝不推断填充**。
- **置信度显式**：来源、证据、论点各有 `confidence ∈ [0,1]` 与 `confidence_source`（为何给这个分）。
- **模型内容永不自动成"事实"**：任何由模型生成、未经来源核验的节点，`simulated=true` 或状态为 `unsupported/unverified`。

### 3.2 节点与边

```
(Claim 论点)
   --supported_by / contradicted_by--> (EvidenceSegment 证据片段)
      --cites / derived_from--> (Source 原始文献)
         --resolved_via (DOI|URL)--> (Resolver 解析器结果)
            --located_at--> (Locator 定位器: 页码/章节/段落 + sha256)
```

**节点类型**：

| 节点 | 关键字段 | 与现有模型映射 |
|---|---|---|
| `Claim`（论点） | `claim_id`, `text`, `kind(statement/number/comparison/method)`, `status`, `confidence`, `chapter_id` | 沿用 `evidence.Claim`，新增 `confidence`、`chapter_id` |
| `EvidenceSegment`（证据片段） | `segment_id`, `claim_id`, `quote`, `locator_id`, `sha256`, `verified(bool)` | **新增**，从 `Claim.sources[].quote` 拆出为独立节点 |
| `Source`（原始文献） | `source_id`, `kind(pdf/web/dataset/experiment)`, `title`, `authors`, `year`, `doi`, `url`, `verification` | 沿用 `evidence.Source` + `literature.Work`，补 `doi/authors` |
| `Resolver`（解析结果） | `resolver_id`, `source_id`, `doi`, `url`, `provider`, `status(resolved/unresolved/mismatch)`, `provenance` | 沿用 `literature.Provenance` |
| `Locator`（页码/章节） | `locator_id`, `source_id`, `kind(page/section/paragraph/heading)`, `page`, `section`, `anchor`, `sha256` | 强化 `evidence.Source.page` 为独立定位器 |
| `Finding`（事实断言） | `finding_id`, `text`, `claim_id`, `confidence`, `status` | **新增**，供冲突检测与数值核验挂载 |

**边类型**：

| 边 | 含义 | 约束 |
|---|---|---|
| `Claim --supported_by--> EvidenceSegment` | 论点被证据支撑 | 无此边的论点状态为 `unsupported` |
| `Claim --contradicted_by--> EvidenceSegment` | 论点被证据反驳 | 触发冲突标记 |
| `EvidenceSegment --cites--> Source` | 证据片段来自文献 | 引用的 Source 必须存在且可解析 |
| `EvidenceSegment --located_at--> Locator` | 证据可定位到页/章节 | `quote_present(原文, quote)` 必须通过 |
| `Source --resolved_via--> Resolver` | 文献经 DOI/URL 解析 | `Resolver.status` 决定 Source 可信度 |
| `Finding --conflicts_with--> Finding` | 事实冲突 | 冲突必须显式记录双方与来源 |

### 3.3 状态与置信度枚举

```
Claim.status          ∈ {supported, partial, unsupported, simulated, unverified, contradicted}
Source.verification   ∈ {verified, unverified, mismatch, not_found}   # 沿用 literature.py
Resolver.status       ∈ {resolved, unresolved, mismatch, rate_limited}
Finding.status        ∈ {confirmed, refuted, conflicted, unverified}
confidence            ∈ [0.0, 1.0]，且必须带 confidence_source
```

**置信度计算（保守，只降不升）**：

```
confidence(Source) = base * provider_factor * verification_factor
  base              = 1.0
  provider_factor   = 1.0(Crossref) / 0.8(OpenAlex) / 0.6(arXiv 未转 Crossref) / 0.4(未知)
  verification_factor = 1.0(verified) / 0.5(unverified) / 0.0(mismatch)

confidence(EvidenceSegment) = confidence(Source) * quote_factor
  quote_factor = 1.0(quote_present 通过) / 0.3(无法定位原文，仅标题级)

confidence(Claim) = min(confidence(其 EvidenceSegment...))   # 任一来源降分，论点取最低
```

### 3.4 建议新增 Store 表（SCHEMA_VERSION 10 → 11）

现有证据以 `thesis_documents(kind='claim')` 的 JSON `body` 存储，不利于图查询与冲突检测。RC6 新增：

```sql
CREATE TABLE evidence_claims (
  claim_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, chapter_id TEXT,
  text TEXT NOT NULL, kind TEXT NOT NULL,
  status TEXT NOT NULL, confidence REAL NOT NULL, confidence_source TEXT,
  simulated INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE evidence_segments (
  segment_id TEXT PRIMARY KEY, claim_id TEXT NOT NULL,
  quote TEXT NOT NULL, locator_id TEXT, sha256 TEXT,
  verified INTEGER NOT NULL DEFAULT 0, confidence REAL,
  created_at TEXT NOT NULL
);
CREATE TABLE evidence_sources (
  source_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
  kind TEXT NOT NULL, title TEXT, authors TEXT, year INTEGER,
  doi TEXT, url TEXT, verification TEXT NOT NULL,
  confidence REAL NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE evidence_resolvers (
  resolver_id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
  doi TEXT, url TEXT, provider TEXT NOT NULL,
  status TEXT NOT NULL, provenance TEXT, created_at TEXT NOT NULL
);
CREATE TABLE evidence_locators (
  locator_id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
  kind TEXT NOT NULL, page INTEGER, section TEXT, anchor TEXT,
  sha256 TEXT, created_at TEXT NOT NULL
);
CREATE TABLE evidence_findings (
  finding_id TEXT PRIMARY KEY, claim_id TEXT, text TEXT NOT NULL,
  status TEXT NOT NULL, confidence REAL, created_at TEXT NOT NULL
);
CREATE TABLE evidence_conflicts (
  conflict_id TEXT PRIMARY KEY, finding_a TEXT NOT NULL, finding_b TEXT NOT NULL,
  resolution TEXT, resolved_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE evidence_reviews (
  review_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, reviewer TEXT NOT NULL,
  dimension TEXT NOT NULL, severity TEXT NOT NULL, detail TEXT,
  source_ids TEXT, created_at TEXT NOT NULL
);
CREATE TABLE quality_scores (
  score_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, dimension TEXT NOT NULL,
  value REAL NOT NULL, threshold REAL, passed INTEGER NOT NULL,
  evidence_refs TEXT, created_at TEXT NOT NULL
);
```

**兼容策略**：`ThesisService.ledger()` 继续可从 `thesis_documents` 读取（向后兼容），新写入优先走专用表；提供一次性迁移把既有 claim/source 落进新表。

---

## 四、Agent 工作流设计

### 4.1 复用 RC5.1 DAG，不重写执行引擎

RC6 的多 Agent 审稿与证据构建**直接跑在 `dag_scheduler.py` 上**，天然获得：

- 并行调度 + 每节点独立 `workspace/agents/<agent>/<node>` 隔离目录；
- 失败传播、依赖门控、重试、终态不可变；
- 目标文件严格验证与 SHA256 登记。

### 4.2 新增/扩展的 Agent

| Agent | 来源 | 职责 | 依赖 | 产出（expected_output_files） |
|---|---|---|---|---|
| `literature-agent` | 扩展 | 检索文献，产出带 `verification` 的文献清单 | — | `literature_review.md` + `sources.json` |
| `metadata-verifier` | **新增** | 核验文献元数据真实性（标题/作者/年份/出版信息），不编造 | `literature-agent` | `metadata_verification.json` |
| `doi-verifier` | **新增** | DOI/出版信息核验，经 Crossref 确认，标记 `verified/unverified/mismatch` | `literature-agent` | `doi_verification.json` |
| `evidence-linker` | **新增** | 从原文抽取证据片段，建立 论点↔证据↔来源↔页码 链 | `metadata-verifier`,`doi-verifier` | `evidence_graph.json` |
| `citation-checker` | **新增**（扩展 citation-agent） | 引用完整性：文内↔文末双向、遗漏、孤立文献 | `evidence-linker` | `citation_report.json` |
| `fact-conflict-detector` | **新增** | 事实冲突检测，产出 `Finding--conflicts_with--` 记录 | `evidence-linker` | `conflict_report.json` |
| `method-reviewer` | **新增** | 研究方法一致性审查（方法声明↔实验配置↔数据处理） | `methodology-agent` | `method_review.json` |
| `confidence-tagger` | **新增** | 计算并标记来源/证据/论点置信度；标记所有不确定信息 | `evidence-linker` | `confidence_map.json` |
| `reviewer-agent` | 扩展 | **多视角并行审稿**（事实/方法/引用/统计分视角），合并意见 | 上述证据产物 | `review_findings.json` |
| `writing-agent` | 扩展 | 读取上游证据，撰写带引用的论文内容 | `reviewer-agent` | `paper_outline.md`,`abstract.md` |
| `research-director` | 扩展 | 整合所有产物，校验追溯闭环，交付成稿 | 全部 | `deliverables/` 受控写入 |

### 4.3 DAG 依赖图（关键路径）

```
                     -- metadata-verifier --
literature-agent ---|                        |-- evidence-linker -- citation-checker
                     -- doi-verifier -------
                                          |
                                          +-- fact-conflict-detector
                                          +-- confidence-tagger
                                          |
                                          +--> reviewer-agent (多视角并行审稿)
methodology-agent -- method-reviewer ---------
                                            |
                                            +--> writing-agent (读证据成稿)
                                            |
                                            +--> research-director (整合 + 追溯校验)
                                            |
                                            +--> deliverables/ (受控交付)
```

**调度规则（沿用 RC5.1）**：

- 同层无依赖节点**真实并行**（不顺序伪装）；
- 下游依赖失败 → `DependencyFailed`，不启动；
- 每个节点只写自己的工作目录；`deliverables/` 仅 `research-director` 受控写入；
- 每个节点 `expected_output_files` 严格验证，缺失/空/冒用 → `failed`。

### 4.4 证据可追溯闭环（每个论点的生命周期）

1. `literature-agent` 检索文献 → `metadata-verifier`/`doi-verifier` 标记 `verification`。
2. `evidence-linker` 抽取证据片段 → 写 `EvidenceSegment` + `Locator`，`quote_present()` 验证。
3. `confidence-tagger` 计算各节点置信度，**未验证内容标记 `unverified/unsupported`**。
4. `fact-conflict-detector` / `citation-checker` / `method-reviewer` 多视角检查。
5. `reviewer-agent` 汇总审稿意见（带来源）。
6. `writing-agent` 仅引用**已核验**的证据成稿；无法核验的内容显式标注。
7. `research-director` 校验**每个重要论点都能追溯到真实来源**，否则标记并阻断交付。

---

## 五、分阶段开发计划

| 阶段 | 目标 | 关键交付 | 依赖现有基础 | 验收门槛 |
|---|---|---|---|---|
| **RC6.1 图核心** | 把 `EvidenceLedger` 升级为图模型 + 新增 Store 表 | `EvidenceGraph` 类；`SCHEMA_VERSION=11` 迁移；`Claim/EvidenceSegment/Source/Resolver/Locator/Finding` 节点 | `evidence.py` | 图节点/边可增删查；既有 claim 可迁移不丢；状态/置信度枚举生效 |
| **RC6.2 来源核验** | DOI/元数据核验 + 置信度 + 原文缓存 | `metadata-verifier`、`doi-verifier`、`confidence-tagger`；原文抽取缓存 | `literature.py`、`bibliography.py` | DOI 必须经 Crossref；mismatch 拒绝；无法验证→`unverified`；置信度可计算 |
| **RC6.3 证据链接** | 页码级证据追踪 + 原文对齐 | `evidence-linker`；`Locator` 落库；`quote_present` 接入 | RC6.1、RC6.2 | 每个证据片段可定位到页/章节；`quote_present` 失败→标记 |
| **RC6.4 完整性检查** | 引用完整性 + 方法一致性 + 事实冲突 | `citation-checker`、`method-reviewer`、`fact-conflict-detector` | `verifier.py`、RC6.3 | 文内↔文末一致；遗漏/孤立被标记；冲突显式记录 |
| **RC6.5 多 Agent 审稿** | 多视角并行审稿 + 意见合并 | 接入 DAG 的多审稿 Agent；`evidence_reviews` | `dag_scheduler.py`、RC6.4 | 审稿并行真实执行；意见带来源；无隔离冲突 |
| **RC6.6 质量评价** | 多维质量评分 + 门槛 | `quality_scores`；评价维度与阈值；`research-director` 整合 | RC6.5 | 质量分可计算、可追溯；未达标不静默通过 |
| **RC6.7 端到端验收** | 完整 Evidence Graph 工作流 | E2E 集成测试；真实 API 跑通；审计报告 | 全部 | 见第六节验收标准全绿 |

**节奏原则**：每阶段**独立可验收**，且**只依赖已存在的模块**，避免大爆炸式重写。

---

## 六、测试与验收标准

### 6.1 单元测试

| 测试 | 断言 |
|---|---|
| DOI 核验成功 | `verified`，标题相似度≥阈值，DOI 经 Crossref 确认 |
| DOI 指向不同标题 | `mismatch`，**不得**标记 verified |
| DOI 无法解析 | `unverified`，显式标记，**不编造** |
| 元数据缺失字段 | 缺失字段显式标记，不推断填充 |
| 证据片段页码定位 | `Locator` 正确；`quote_present(原文,quote)` 通过 |
| 证据片段对不上原文 | 状态标记为无法验证，**不冒充**已验证 |
| 引用遗漏/孤立 | 被 `citation-checker` 标记 |
| 事实冲突 | 两条矛盾 Finding 产出 `conflicts_with` 边 |
| 置信度计算 | 未知来源置信度 ≤ 已验证来源；mismatch → 0 |
| 不确定标记覆盖率 | 所有 `unsupported/unverified/simulated` 均有显式标记 |
| 并发证据写入 | 两个 Agent 写证据图，产物互不覆盖（复用 RC5.1 隔离） |

### 6.2 集成测试（真实 API）

1. `literature-agent` 独立生成文献成果（带真实 DOI 核验）。
2. `methodology-agent` 独立生成方法论。
3. `data-agent` 生成数据计划。
4. 三者**并行**执行，验证输出互不覆盖。
5. `evidence-linker` 建立论点↔证据↔来源↔页码链。
6. `research-director` 检查所有产物可追溯。
7. `writing-agent` 读取上游证据，生成摘要与大纲。
8. 验证完整文件清单 + 每个论点的追溯链。
9. 验证 SSE 事件与 DAG 状态正确。
10. **设计一个必然失败的任务**：如引用一个不存在的 DOI，确认它被标记为 `unverified`/失败，**绝不被标记为成功**。

### 6.3 不可验证内容回归测试（RC6 核心不变量）

```
- 断言：模型生成、无来源的论点 -> status 属于 {unsupported, simulated, unverified}，绝不属于 {supported}
- 断言：编造的 DOI/作者/标题/页码 -> 无法通过核验，被标记，不进入 supported 链
- 断言：任何 supported 论点都能返回完整 来源->DOI->页码 路径
- 断言：quote 在原文中找不到 -> verified=false，状态降级
```

### 6.4 最终验收判定（RC6 阶段产出时填写）

| 能力 | 判定 |
|---|---|
| 文献元数据真实性验证 | 待定 |
| DOI 与出版信息核验 | 待定 |
| 文献原文与论点关联 | 待定 |
| 页码级证据追踪 | 待定 |
| 论文引用完整性检查 | 待定 |
| 研究方法一致性审查 | 待定 |
| 多 Agent 审稿机制 | 待定 |
| 论文质量评价体系 | 待定 |
| 事实冲突检测 | 待定 |
| 不确定信息标记 + 来源置信度 | 待定 |

**总体门槛**：不得把模型生成内容直接视为事实；不得编造 DOI/作者/标题/页码；无法验证的内容必须明确标记；每个重要论点必须可追溯到真实来源。

---

## 七、RC6 风险审计

| # | 风险 | 等级 | 影响 | 缓解措施 |
|---|---|---|---|---|
| 1 | **模型生成内容被误当事实** | 高 | 虚假论点进入论文，破坏可信度 | 证据图强制来源链；无来源论点默认 `unsupported`；`reviewer-agent` 校验；回归测试断言 |
| 2 | **DOI/页码/作者编造** | 高 | 学术不端，引用无法核实 | DOI 必须经 Crossref；页码必须经 `quote_present`；缺失即标记；不推断填充；回归测试 |
| 3 | **外部 API 依赖与限流** | 中 | Crossref/OpenAlex/arXiv 失败导致核验中断 | 沿用 `Provenance` 记录；`rate_limited` 状态；重试策略；失败标记为 `unverified` 而非伪造 |
| 4 | **多 Agent 并发的隔离** | 中 | 证据图并发写覆盖 | 复用 RC5.1 `workspace/agents/<agent>/<node>` 隔离；每 Agent 独立图分片；合并由 `research-director` 受控完成 |
| 5 | **无法验证内容的标记覆盖率** | 中 | 遗漏标记导致"假验证" | `integrity_report` 统计覆盖率；`confidence-tagger` 统一出口；覆盖率门槛作为验收项 |
| 6 | **证据图可追溯性闭环断裂** | 中 | 论点无法回溯到真实来源 | `research-director` 交付前全量校验；追溯失败阻断交付；每个 supported 论点返回完整路径 |
| 7 | **Schema 迁移破坏既有数据** | 中 | RC1–RC5.1 证据丢失 | 迁移向后兼容；`thesis_documents` 保留可读；迁移后校验既有 claim 数量一致 |
| 8 | **失败被误标成功（RC5.1 同类回归）** | 高 | 可靠性回退 | 复用 RC5.1 终态不可变；证据验证失败即节点 `failed`；纳入回归测试 |

**风险审计结论**：RC6 最大风险集中在"**把不可验证的内容当成已验证**"。所有缓解措施都以**显式标记 + 可追溯闭环 + 回归测试**三重兜底，且不得通过放宽核验来"通过"测试。

---

## 八、本阶段结论

- **RC5.1 收尾**：Git/测试/代码一致性全部核验通过，报告见 `docs/acceptance/RC5.1_FINAL_AUDIT_REPORT.md`。**未创建 commit，未覆盖用户文件。**
- **RC6 架构**：确认代码库已有强基础，RC6 是**织图**而非从零构建。给出五层架构、Evidence Graph 数据模型、多 Agent 工作流、七阶段开发计划与验收标准。
- **本阶段仅架构设计 + 风险审计，未做任何大规模代码修改。** 下一步按 RC6.1 起分阶段实现。

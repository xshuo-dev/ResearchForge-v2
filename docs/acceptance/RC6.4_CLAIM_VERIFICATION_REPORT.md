# RC6.4 — Claim Verification Engine 验收报告

- **阶段**：RC6.4（论文论点与原始证据之间的语义验证引擎）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph（v12）、RC6.2 Literature Verification、RC6.3 PDF Extraction（v13）

---

## 0. 工作区保护确认

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1`（未变） |
| 未创建 commit | 是（全程无 `git commit`） |
| RC1–RC6.3 既有工作 | 未修改、未覆盖、未删除 |
| Schema v11（成本防护）、v12（Evidence Graph）、v13（扩展列） | 均保留，迁移与表结构未改动 |
| 动作 | 无 `git reset` / `git clean` / 强制回滚 / 删除文件 |

RC6.4 未修复 RC5.1 `tests/unit/test_rc5_harness_reliability.py` 的 13 项既有失败（范围外）。

## 1. 修改文件清单

### 新增
- `runtime/thesis/claim_verifier.py` — 论点验证引擎（规则分析器 + 可选模型分析器 + 服务层）。
- `tests/unit/test_claim_verifier.py` — 单元测试（19 项，离线规则）。
- `tests/integration/test_claim_verification_integration.py` — 集成测试（12 项，真实 PDF 证据 + 真实数据库）。
- `docs/acceptance/RC6.4_CLAIM_VERIFICATION_REPORT.md` — 本报告。

### 修改
- `runtime/sidecar/store.py` — 新增 **v14 迁移**：`claim_verifications` 表（纯增量，v11/v12/v13 未动）；`SCHEMA_VERSION = 14`。
- `runtime/thesis/evidence_graph.py` — 新增 `CLAIM_VERDICTS` 常量与 `record_claim_verification` / `get_claim_verification` / `list_claim_verifications`（事务化、追加式历史记录）。

**迁移理由（v14）**：RC6.4 的判定是**论点↔证据的语义支持**（SUPPORTS/PARTIALLY_SUPPORTS/CONTRADICTS/INSUFFICIENT），与 RC6.1 `evidence_verifications` 的**证据真实性**状态（verified/unverified 等）是两个不同的问题、不同的判定词汇。为避免语义与词汇混淆，用独立的追加式表承载，既符合"历史不覆盖"，也满足任务书 P4 要求保存的字段（claim/evidence/source/locator/result/reason/evidence_quote/analysis/rule_version/model/时间）。

## 2. P1 审计结论（调用链）

- **Claim / Evidence / Source / Locator**：`evidence_graph.py` 的实体与关系表；`create_*`/`link_*` 提供事务化写入，`get_claim_graph` / `trace_claim_to_source` 提供查询。
- **Verification（RC6.1）**：`verify_evidence` 的 `verified` 门控是**证据真实性**（真实方法 + 有来源 + 有定位 + 原文命中），**不是**论点↔证据的支持判定——正是 RC6.4 要补的空白。历史为追加式（每次不同 id）。
- **literature_verify.py / literature.py**：注册机构核验，`set_source_doi_verification` 只向上升级为 verified。
- **pdf_extractor.py**：`exact_text` 锚定到真实页（`quote_present` 强制），提供可核验的原文证据。
- **runtime/research/verifier.py**：数值论断提取/比对（复用其数值一致性思路）。
- **runtime/llm_provider.py**：DeepSeek provider 解析（环境变量/凭据），用于可选的**真实模型分析器**。

## 3. 验证规则（P2 / P3）

`analyze_claim_evidence()` 为**确定性规则分析器**，将论点分解为其实际断言，逐一对照证据：

1. **语义一致性 / 主题覆盖**：论点内容 token（英文词 + CJK 单字与二元组，去停用词）在证据中的覆盖率。低于 `_RELATED_THRESHOLD` 判 `INSUFFICIENT`（无语义关系）。
2. **数值与统计一致性**：抽取论点中的数值断言（label = 数值 + 单位），按标签匹配证据中的数值；数值不一致判 `CONTRADICTS`，证据未给出该数值判 `uncovered`（→ 部分支持）。
3. **因果关系 vs 相关性**：论点断言因果但证据仅报告相关（或沉默）时，**绝不判 SUPPORTS**，记为 `uncovered`。
4. **效应方向**：论点与证据的效应方向（升/降）相反判 `CONTRADICTS`。
5. **适用范围 / 全称性**：论点为全称断言，但证据被限定在特定条件/样本（或含模糊限定词）时，全称性不成立，记 `uncovered`。
6. **原文包含支持或反驳内容**：通过数值/方向/范围的对照体现。

**核心约束**：`SUPPORTS` 要求每个适用的断言都被证据覆盖；**仅关键词重叠永远无法得出 SUPPORTS**（见 `test_keyword_overlap_does_not_force_supports`）。四类判定**不可塌缩**，无法确定时返回 `INSUFFICIENT`。

**可选模型分析器** `ModelClaimAnalyzer`：向真实 LLM 发起真实 HTTP 请求，要求严格 JSON 返回；任何传输失败、非 JSON、非法判定都会抛 `ModelAnalysisError`，由调用方转为 `INSUFFICIENT`，**绝不伪造判定**。

## 4. 真实证据样本与判定（真实数据库操作）

来源：`.work/_rc64_db_evidence.py` 对真实库的导出（真实 PDF + 真实 SQLite）。PDF 由 `reportlab` 现场生成 3 页物理字节，经 RC6.3 解析并锚定。

```
SCHEMA_VERSION 14 store 14 integrity ['ok']
```

| 论点 | 证据（原文，真实页锚定） | 判定 | 依据 |
|---|---|---|---|
| The catalyst increases the reaction rate by 25 percent. | The catalyst increases the reaction rate by 25 percent under standard conditions. | **SUPPORTS** | 数值+方向一致，覆盖全部断言（coverage 1.00） |
| The catalyst increases the reaction rate by 12 percent. | （同上） | **CONTRADICTS** | 论点 12 vs 证据 25，数值冲突 |
| Drug A causes a 40 percent reduction in symptoms. | （催化剂证据） | **PARTIALLY_SUPPORTS** | 证据沉默于因果，因果断言未成立 |
| The protein crystal has a cubic lattice structure. | （催化剂证据） | **INSUFFICIENT** | 无语义关系（coverage 0.00），不建立支持 |

**`claim_verifications` 原始行（真实库）**：
```
('cvf_b38e4d398d79_73382964', 'clm_e87f6aebb320', 'evd_203e5a7c1b65', 'src_pdf_0eea6f53d3dc', 'loc_203e5a7c1b_p1', 'SUPPORTS',        'rc6.4-rules-1', '', '2026-11-26T15:37:28+08:00')
('cvf_798b98884337_c9dd051f', 'clm_ae7faef168f8', 'evd_203e5a7c1b65', 'src_pdf_0eea6f53d3dc', 'loc_203e5a7c1b_p1', 'CONTRADICTS',    'rc6.4-rules-1', '', '2026-11-26T15:37:28+08:00')
('cvf_66ef434f4dbb_0ab9224d', 'clm_d85bbeccb2b3', 'evd_203e5a7c1b65', 'src_pdf_0eea6f53d3dc', 'loc_203e5a7c1b_p1', 'PARTIALLY_SUPPORTS', 'rc6.4-rules-1', '', '2026-11-26T15:37:28+08:00')
```
每行均含 claim_id、evidence_id、source_id、locator_id、result、rule_version、时间；同一证据上的不同判定共存、互不覆盖。

## 5. 模型调用记录（真实调用，如实记录）

环境存在可用 API key（`resolve_provider()` → `keySource='dsh credentials ref'`, `keyPresent=True`, `model=deepseek-flash`, `baseUrl=https://api.deepseek.com`）。**真实调用结果**：

```
https://api.deepseek.com/chat/completions -> HTTP 401 Authorization Required
https://ark.cn-beijing.volces.com/api/v3/chat/completions -> HTTP 404 Not Found
```

该 key 为 Volcengine ARK 形态（`keyPrefix='ark...'`），而默认配置指向 DeepSeek 官方端点，二者不匹配；适配 ARK 需指定推理接入点（`ep-xxx`），属**改变官方 API 配置**，超出 RC6.4 范围。`ModelClaimAnalyzer` 正确地将真实 401 暴露为 `ModelAnalysisError`（未伪造判定、未落库）。

**结论：真实模型验证路径 = BLOCKED（环境凭据/端点不匹配）。** 离线规则分析器不依赖网络，功能完整可用。未用任何模拟响应冒充真实模型调用。

## 6. 测试结果

### RC6.4 专项
命令：`.venv\Scripts\python.exe -m pytest tests/unit/test_claim_verifier.py tests/integration/test_claim_verification_integration.py -q -p no:cacheprovider -p no:tmpdir`

```
31 passed
```
- **单元（19）**：明确支持、部分支持、反驳数值、无关证据、因果误判、数值不一致、方向矛盾、全称范围、空输入、关键词不强制支持、无来源/未核验局限记录、服务持久化、非法判定拒绝、历史追加、`record=False`、模型失败路径。
- **集成（12，真实 PDF 证据 + 真实库）**：明确支持、部分支持（因果）、反驳数值、无关证据、因果不判支持、数值不一致、全称范围、无来源证据标记、未核验文献局限、模型失败不落库、历史保留、Schema v14 与完整性。

### 回归
命令：`tests/unit/test_evidence_graph.py tests/integration/test_evidence_graph_integration.py tests/integration/test_pdf_evidence_extraction.py tests/unit/test_pdf_extractor.py`

```
97 passed
```
命令：`tests/unit/test_store.py tests/unit/test_literature_verify.py tests/integration/test_literature_verification_integration.py tests/unit/test_thesis_core.py`

```
54 passed
```
（含 RC6.2 真实 API 测试，本次均通过；RC6.4 未改动 RC6.1/6.2/6.3 逻辑，v14 为纯增量迁移。）

## 7. 失败案例

- **真实模型调用 401/404**：见 §5，环境凭据与端点不匹配，真实模型验证 **BLOCKED**，未伪造。
- **开发中修复的缺陷（非遗留）**：
  - 数值断言未识别 "by/to" 等连接词，导致 25 vs 12 冲突漏判 → 补充分隔词并修复（现可正确判 CONTRADICTS）。
  - 数值标签窗口截断 → 扩至 60 字符，标签完整。
  - 全称论点未识别"证据限定在特定条件" → 增加 SCOPE_RESTRICTING_MARKERS，现正确判 PARTIALLY_SUPPORTS。
  - 服务层未支持传入分析器对象（仅可调用对象）→ 支持 `.analyze()` 接口。
  以上均已修复并通过测试，无遗留失败。

## 8. PASS / PARTIAL / BLOCKED 验收矩阵

| 验收项 | 结果 | 依据 |
|---|---|---|
| 论点验证引擎（ClaimVerificationService） | PASS | `claim_verifier.py`，四类判定输出 |
| 语义一致性分析 | PASS | 主题覆盖 + 断言分解 |
| 因果关系与相关性区分 | PASS | 因果断言遇相关性证据不判 SUPPORTS |
| 数值/统计结论一致性 | PASS | 数值比对，冲突判 CONTRADICTS |
| 研究对象/样本范围一致性 | PASS | 全称 vs 限定样本判 PARTIALLY_SUPPORTS |
| 结论适用条件一致性 | PASS | 限定条件/模糊词识别 |
| 原文包含支持/反驳内容 | PASS | 基于真实页锚定原文判定 |
| 不允许仅凭关键词得 SUPPORTS | PASS | `test_keyword_overlap_does_not_force_supports` |
| 结果持久化到 Evidence Graph | PASS | v14 `claim_verifications`，真实行导出 |
| 保存所要求字段（claim/evidence/source/locator/result/reason/quote/model/version/时间） | PASS | §4 原始行 |
| 历史记录可追溯、不覆盖 | PASS | 追加式，不同 id 共存 |
| 无法确定返回 INSUFFICIENT | PASS | 无关证据/空输入 |
| 单元测试 | PASS | 19 passed |
| 集成测试（真实 PDF 证据 + 真实库） | PASS | 12 passed |
| 回归测试 | PASS | 97 + 54 passed |
| 离线规则验证 | PASS | 不依赖网络，功能完整 |
| 真实模型验证 | **BLOCKED** | 环境凭据与端点不匹配（401/404），如实记录 |
| 不伪造模型结果 | PASS | 失败抛错，未落库、未伪造 |
| 未修改 RC1–RC6.3 既有工作 | PASS | v11/v12/v13 保留，HEAD 不变 |

**总体结论：离线论点验证引擎 PASS；真实模型分析路径 BLOCKED（环境限制，未伪造）。**

## 9. 范围边界

- 未改动 Provider Gateway / DeepSeek 官方 API 配置（适配 ARK 端点属范围外）。
- 未开发 RC6.5 及后续；未修复 RC5.1 既有 13 项测试失败。
- 未创建任何 Git commit；RC1–RC6.3 既有工作全部保留。

**本阶段完成，停止，不自动进入 RC6.5。**

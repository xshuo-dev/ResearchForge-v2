# RC6.2 — Literature Authenticity Verification 验收报告

- **阶段**：RC6.2（真实文献元数据核验：数据源接入 + 六状态验证规则 + Evidence Graph 集成）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未创建任何 commit）
- **依赖**：RC6.1 Evidence Graph（v12）
- **范围**：文献真实性/元数据核验；**未**改动 RC5.1 成本防护 v11，**未**修复 RC5.1 的 13 项测试失败

---

## 0. 执行前保护（P0）

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| 分支 | `fix/thesis-workspace-delivery-rc1`（未变） |
| RC5.1 成本防护 v11 | 保留，未改动（`llm_call_log`/`budget_ledger`/`budget_state`） |
| RC6.1 Evidence Graph v12 | 保留（`SCHEMA_VERSION = 12`，证据表齐全） |
| 执行动作 | 无 `reset`/`clean`/`checkout --`/回滚；未创建 commit |
| RC5.1 的 13 项测试失败 | **未擅自修复**（维持原样，与本阶段无关） |

## 1. 修改文件清单

**新增**
- `runtime/thesis/literature_verify.py` — 六状态验证、字段比对、`LiteratureVerifier`、`record_verification`（Evidence Graph 集成）
- `tests/unit/test_literature_verify.py` — 单元测试（16 项，确定性 fake provider）
- `tests/integration/test_literature_verification_integration.py` — 集成测试（13 项，含 3 项真实 API）
- `docs/acceptance/RC6.2_LITERATURE_VERIFICATION_REPORT.md` — 本报告

**修改（最小、增量）**
- `runtime/thesis/literature.py` — 新增 `RecordNotFound`/`SourceUnavailable` 异常；`_get_json` 区分“无记录(404)”与“服务不可用”；`Crossref`/`OpenAlex` 新增 `fetch_by_doi()`
- `runtime/thesis/evidence_graph.py` — `set_source_doi_verification()`（只升级，不降级）；`verify_evidence` 的 DOI 方法不再强制页码定位；验证记录 id 加随机后缀（历史可累积）；`claim_verification_status` 支持 `partially_verified`
- `runtime/thesis/__init__.py` — 导出 `LiteratureVerifier`/`record_verification`
- `pytest.ini` — 注册 `realnetwork` marker

**未修改**：`bibliography.py`、`verifier.py`、`store.py`、`service.py`。

## 2. P1 审计：现有数据模型与状态

| 模块 | 现有能力 | RC6.2 处置 |
|---|---|---|
| `literature.py` | `Work`（title/authors/year/doi/venue）、`Provenance`（provider/query/url/time/status）、`Crossref`/`OpenAlex`/`Arxiv`、`Work.verification ∈ verified/unverified/mismatch` | 复用其真实请求与 Provenance；**其 3 态不足以表达 RC6.2 的 6 态**，故新增独立验证层；`_get_json` 原将 ≥400 统一抛 `LiteratureError`，无法区分 404 与 5xx/超时，已修复 |
| `evidence_graph.py` | `Source`（doi/doi_verification/doi_source）、`evidence_verifications`（append-only 历史）、`verify_evidence`（verified 需 DOI 经核验） | 直接复用；新增“只升级 DOI 核验结论”的写入入口，保证未经核验信息不覆盖可信数据 |
| `bibliography.py` | `Record`（title/authors/year/venue/doi） | 作为核验输入，未改动 |
| `verifier.py` | 数值声明核验 | 与文献元数据正交，未使用、未改动 |
| `store.py` | v12 证据表 | 无需迁移（核验结果写入现有 `evidence_verifications`） |

**状态转换规则（RC6.2）**：以 `LiteratureVerifier.verify()` 返回六态，经 `outcome_to_verification_status()` 映射进图。

## 3. 数据源及接口（P2）

| 数据源 | 接口 | 用途 | 可达性（本次实测） |
|---|---|---|---|
| **Crossref**（优先） | `GET /works/{doi}`（DOI 精确查询） | DOI 精确核验、标题/作者/年份/期刊比对 | 可达（真实 200 响应） |
| **OpenAlex**（第二来源） | `GET /works/https://doi.org/{doi}` | 交叉验证、冲突检测 | 可达（真实 200 响应） |

支持能力：
- **DOI 精确查询**：`fetch_by_doi` 按 DOI 取回注册元数据。
- **标题检索/比对**：`title_similarity`（阈值沿用 `TITLE_MATCH_THRESHOLD=0.72`）。
- **作者匹配**：去序、大小写/分隔符归一后的包含式匹配（声明作者须全部出现在注册记录中）。
- **发表年份匹配**：四位年份归一比对。
- **期刊/出版物匹配**：venue 归一后的包含式匹配。
- **DOI 与标题交叉验证**：DOI 命中后以注册标题与声称标题做相似度交叉验证。

**外部数据溯源**：每个 provider 的 `Provenance`（provider、query、url、requested_at、elapsed_ms、status）及原始注册元数据（`raw.registered`）全部保留在 `VerificationResult` 与图的 `detail` 中。

## 4. 验证规则（P3）— 六状态

| 状态 | 触发条件 |
|---|---|
| `VERIFIED` | 可达注册机构确认记录存在，且所有提供的字段均匹配 |
| `PARTIALLY_VERIFIED` | 记录存在，但部分声称字段不匹配（标题/作者/年份/期刊/DOI） |
| `METADATA_CONFLICT` | 同一标识在**可达**机构间解析到**不同作品**（标题不一致） |
| `NOT_FOUND` | 可达机构明确无此记录（404/空结果） |
| `UNVERIFIABLE` | 无 DOI 可精确查询，或无可比对字段 |
| `SOURCE_UNAVAILABLE` | 注册机构无法访问（超时 / 5xx / 限流 429 / 传输失败） |

**强制不变量**
1. **网络失败 ≠ 文献不存在**：`SourceUnavailable` 与 `RecordNotFound` 严格分离；“某源确认无记录 + 另一源不可达”判为 `SOURCE_UNAVAILABLE`（不可判定），不判 `NOT_FOUND`。
2. **不凭模型/摘要标 VERIFIED**：`VERIFIED` 必须有真实注册响应且字段匹配；`record_verification` 仅接受映射到**真实验证方法**（`crossref_doi`/`openalex_doi`）的 provider，其余 provider 名（如 `model_memory`）无法产生 `verified` 记录，也无法升级 DOI 核验结论。
3. **跨机构“冲突”的语义**：仅当标题/DOI 不一致才判 `METADATA_CONFLICT`；作者列表或期刊写法差异属正常的机构收录差异，**不**判冲突。

## 5. Evidence Graph 集成（P4）

`record_verification()` 将核验结果写入 `EvidenceGraphService.verify_evidence()`，保存：
- **数据来源**（`provider` + 每源 Provenance）、**核验时间**（`created_at` + `requestedAt`）、
- **匹配字段**（`matchedFields`）与**不匹配字段**（`mismatchedFields`）、**每字段比对明细**、**注册/声称原始元数据**、**每源响应状态**。
- **历史保留**：验证记录为 append-only，同一证据重复核验累积多条，不覆盖。
- **不允许未核验信息覆盖可信数据**：`set_source_doi_verification()` **只升级**；`PARTIALLY_VERIFIED`/`NOT_FOUND`/`SOURCE_UNAVAILABLE` 等结果不会把已核验 DOI 改回未核验，也**不会**把未核验 DOI 标为已核验。

## 6. 测试（P5）

命令：
```
.venv/Scripts/python.exe -m pytest tests/unit/test_literature_verify.py tests/integration/test_literature_verification_integration.py -q -p no:cacheprovider -p no:tmpdir
```
**原始结果**（完整日志 `_rf_rc62_tests.log`）：
```
29 passed in 6.00s
```
覆盖：真实 DOI、错误 DOI、标题不匹配、作者不匹配、年份不匹配、查无记录、API 超时、API 限流、外部服务不可用、重复核验、历史核验记录保留、网络失败≠不存在、伪造 provider 无法标 verified。

**真实 API 请求证据**（`_rf_rc62_realapi_evidence.log`，真实调用 Crossref + OpenAlex）：
```
[REAL DOI]     outcome=PARTIALLY_VERIFIED providers=[('crossref',True),('openalex',True)] matched=['doi','title','year'] mismatched=['authors']
[WRONG TITLE]  outcome=PARTIALLY_VERIFIED providers=[('crossref',True),('openalex',True)] matched=['doi','year'] mismatched=['title']
[WRONG DOI]    outcome=NOT_FOUND       providers=[('crossref',False,record_not_found),('openalex',False,record_not_found)]
```
- 真实 DOI 用例判 `PARTIALLY_VERIFIED`（作者 "John M." 不在 AlphaFold 作者中）——诚实结论，未夸大为 VERIFIED。
- 真实 API 测试标注 `@pytest.mark.realnetwork`；**网络不可达时跳过并标记 `BLOCKED: Crossref unreachable`，绝不以模拟响应冒充真实验证**（本次运行网络可达，3 项均真实执行并通过）。

**回归验证**（RC6.1 + 既有相关测试，确认未破坏既有工作）：
```
.venv/Scripts/python.exe -m pytest tests/unit/test_literature_verify.py tests/integration/test_literature_verification_integration.py tests/unit/test_evidence_graph.py tests/integration/test_evidence_graph_integration.py tests/unit/test_store.py tests/unit/test_thesis_core.py tests/unit/test_provider.py tests/unit/test_conversation_store.py -q
108 passed
```

## 7. 实现中发现并修复的缺陷

| 缺陷 | 影响 | 修复 |
|---|---|---|
| `_fetch` 丢弃 `fetch_by_doi` 返回的 Provenance，回落到空 url | 核验无法追溯真实请求地址 | 改用实际返回的 Provenance |
| `claim_verification_status` 将纯 `partially_verified` 误判为 `unverified` | 部分核验结论被吞掉 | 增加 `partially_verified` 透传 |
| 验证记录 id 完全确定，重复核验触发 UNIQUE 冲突 | 历史核验记录无法累积（违反 P4） | 验证记录 id 加随机后缀，保证 append-only 可累积 |
| DOI 核验结论在验证被拒**之前**就被升级 | 伪造 provider 仍能把 DOI 标为已核验 | 升级以“真实验证方法”为前置条件 |

## 8. 未解决问题

- **真实 API 测试的间歇性**：`realnetwork` 测试依赖外网；本次运行可达并全部通过，但网络波动时会按设计跳过并标记 `BLOCKED`（非通过，也非伪报）。
- **RC5.1 的 13 项测试失败**：与本阶段无关，按要求**未修复**。
- **版本号**：沿用 RC6.1 的 v12（RC6.2 无需新迁移，核验结果写入既有 `evidence_verifications`），未新建迁移版本。

## 9. 验收矩阵

| # | 验收标准 | 状态 | 证据 |
|---|---|---|---|
| 1 | Crossref DOI 精确查询接入 | **PASS** | `test_real_api_real_doi_verified`、`test_registry_404_classified_as_not_found` |
| 2 | 标题/作者/年份/期刊/DOI 交叉验证 | **PASS** | `test_partially_verified_on_title/author/year_mismatch`、`compare_fields` 测试 |
| 3 | 六状态区分 | **PASS** | `test_verified_/partially_/not_found_/source_unavailable_/metadata_conflict` |
| 4 | 网络失败≠不存在 | **PASS** | `test_network_failure_is_not_reported_as_not_found`、`test_mixed_not_found_and_unavailable` |
| 5 | 不凭模型/摘要标 VERIFIED | **PASS** | `test_stub_provider_cannot_fabricate_verified` |
| 6 | 核验结果写入 Verification（来源/时间/匹配/不匹配） | **PASS** | `test_record_verification_persists_provenance_and_fields` |
| 7 | 历史核验记录保留 | **PASS** | `test_repeated_verification_keeps_history` |
| 8 | 未核验信息不覆盖可信数据 | **PASS** | `test_partial_result_keeps_doi_unverified`、`test_not_found_result_keeps_doi_unverified` |
| 9 | 真实 API 测试标注真实结果 | **PASS** | `realnetwork` 3 项 + `_rf_rc62_realapi_evidence.log` |
| 10 | 保留 RC5.1 v11 / RC6.1 v12 | **PASS** | 回归 108 passed；`test_schema_12_intact_for_verification` |
| 11 | 未修复 RC5.1 的 13 项测试失败 | **PASS** | 未触碰该文件 |

**总体判定：PASS**。

## 10. 本阶段禁止事项确认

未开发完整 RC6 多 Agent 工作流；未大规模重构 Agent Loop；未改 Provider Gateway / DeepSeek 配置；未重做前端；未做无关清理；未创建未经授权的 commit。按要求完成 RC6.2 后停止，未进入 RC6.3。

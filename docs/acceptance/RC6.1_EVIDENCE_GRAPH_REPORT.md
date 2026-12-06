# RC6.1 — Evidence Graph Core 验收报告

- **阶段**：RC6.1（Evidence Graph 核心：数据模型 + SQLite 迁移 + 服务层 + 验证规则 + 测试）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（工作区未创建任何 commit）
- **范围**：仅图核心、数据库迁移、基础服务与测试；**未**开发 RC6 多 Agent 工作流

---

## 0. 执行前保护（已确认）

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（与 RC1 基线一致） |
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1` |
| RC1–RC5.1 既有工作 | 未修改、覆盖或删除；未执行 `git clean` / `checkout --` / `reset --hard`；未创建 commit |
| `docs/architecture/`（untracked） | 全部保留，含 `RC6_EVIDENCE_GRAPH_ARCHITECTURE.md` |

工作区在开始前已存在大量**未提交**的 RC5.1 工作（含 `runtime/sidecar/store.py` 的 v11 成本防护迁移）。本阶段**未触碰**这些内容，仅在其上增量扩展。

---

## 1. 修改文件清单

**新增**
- `runtime/thesis/evidence_graph.py` — Evidence Graph 数据模型、边、服务层 `EvidenceGraphService`、验证规则、旧数据回填
- `tests/unit/test_evidence_graph.py` — 单元测试（19 项）
- `tests/integration/test_evidence_graph_integration.py` — 集成测试（23 项）
- `docs/acceptance/RC6.1_EVIDENCE_GRAPH_REPORT.md` — 本报告

**修改（最小范围、增量）**
- `runtime/sidecar/store.py` — 新增 v12 迁移块（证据图表 + 索引）、迁移原子性修复（`BEGIN`）、启动后旧数据回填钩子
- `runtime/thesis/__init__.py` — 导出 `EvidenceGraphService` / `VerificationError`

**未修改**：`evidence.py`、`literature.py`、`bibliography.py`、`review.py`、`verifier.py`、`workflow.py`、`agent_registry.py`、`service.py`（均保持原样，旧调用方兼容由测试验证）。

---

## 2. P0 架构兼容性审计结论

| 模块 | 实际实现 | 结论 |
|---|---|---|
| `evidence.py` | `EvidenceLedger` / `Claim` / `Source` 为**内存** dataclass 容器；持久化仅为 `thesis_documents(kind='claim')` 里的 JSON body，无稳定跨实体 ID、无显式边 | **点状，无图结构**。`Claim.status()` 在 `resolver=None` 时把**全部**来源计为已解析——存在“模型自证已验证”风险 |
| `literature.py` | `Work.verification ∈ verified/unverified/mismatch`；DOI 经 Crossref 确认 + 标题相似度 | DOI 核验**可复用**，为 v12 提供真实验证来源 |
| `bibliography.py` | `Record`（title/authors/year/doi…） | 引用完整性源数据 |
| `review.py` | `integrity_report()`（`unsupported_claim` 等 flag） | 完整性检查起点，未改动 |
| `verifier.py` | 数值核验（`verified/mismatch/unverified`） | 未改动，与证据图正交 |
| `workflow.py` | LangGraph 阶段机 | RC6 工作流阶段，本阶段不涉及 |
| `agent_registry.py` | 10 个已注册 Agent | RC6 多 Agent 执行主体，本阶段不涉及 |
| `store.py` | `MIGRATIONS` 字典 + `schema_migrations` 表，逐版本事务迁移 | **迁移机制现成**，直接复用 |

**审计关键发现**
1. 旧证据是“JSON 塞进 body”，无真实图，`EvidenceLedger` 调用方仅 `thesis/service.py` 与测试使用。
2. `SCHEMA_VERSION` 在**未提交的 RC5.1** 工作里**已是 11**，且 v11 已被成本防护表（`llm_call_log` / `budget_ledger` / `budget_state`）占用；架构文档也把证据图指向 v11——**版本号冲突**。
3. 迁移用 `with conn:` 包裹，但 Python `sqlite3` 默认自动提交 DDL，失败时**不会真正回滚**整版本。

---

## 3. Schema 迁移前后对比（含版本偏差说明）

### 3.1 版本号偏差（重要，非默认行为）

任务书要求 `SCHEMA_VERSION = 11`，但**迁移前真实版本已是 11 且被 RC5.1 成本防护表占用**（工作区实测确认）。若强行把证据图也放进 v11，会覆盖/丢弃 RC5.1 既有工作，违反最高优先级保护要求（“不得修改、覆盖或删除现有 RC1–RC5.1 工作”）。

**处理**：保留真实 v11，将 Evidence Graph 作为**新增的 v12**（纯增量、`CREATE IF NOT EXISTS`）。功能与验收目标完全一致；版本号按“不破坏既有工作”原则调整为 12。**这是本阶段唯一对任务书字面值的偏差，属有意为之并在此声明。**

### 3.2 迁移前（v11）表
`approvals, artifacts, audit, budget_ledger, budget_state, conversations, conversation_messages, dag_nodes, dag_runs, events, extensions, llm_call_log, model_pricing, projects, run_history, runs, schema_migrations, settings, tasks, thesis_chapters, thesis_documents, thesis_projects`

### 3.3 迁移后（v12）新增表
| 表 | 作用 |
|---|---|
| `evidence_claims` | 论点（stable id + confidence + created_at/by） |
| `evidence_sources` | 原始文献（title/authors/doi/url/year + **doi_verification** 与 DOI 来源） |
| `evidence_segments` | 证据片段（quote + **quote_sha256** + confidence） |
| `evidence_locators` | 定位器（page/section/ref，强类型） |
| `evidence_citations` | 引用关系（Claim → Citation → Source） |
| `evidence_claim_evidence` | 边：Claim–Evidence，含 **support 类型**（support/contradict/partial_support/uncertain） |
| `evidence_evidence_source` | 边：Evidence → Source |
| `evidence_evidence_locator` | 边：Evidence → Locator |
| `evidence_verifications` | 验证记录（状态 + 方法 + 明细 + 验证者） |
| `legacy_evidence_claims` | 旧 EvidenceLedger 原始留档 + `mapped` 迁移状态 |

另建 11 个索引（claim/source/evidence/locator 及其边、verification、legacy）。

**兼容性**：所有新表均为 `CREATE IF NOT EXISTS`；旧表、旧数据、旧外键语义全部保留；v11 成本防护表经测试确认仍在。

### 3.4 迁移机制
- 每版本**显式 `BEGIN`** 事务，失败整版本回滚（修复了原 `with conn:` 不回滚 DDL 的缺陷，见 §5）。
- 幂等：重复启动、重复 `migrate()` 均为 no-op。
- 支持 `migrate(to=...)` 上/下滚动。
- 迁移后（及每次启动时）运行**旧数据回填**，不静默丢弃。

---

## 4. 数据模型与关系（P1）

**实体**：Claim、Evidence、Source、Citation、Locator、Verification，均有稳定 `*_id`、创建时间与来源（`created_by`）。

**边（方向 + 类型明确）**
- `Claim --supported_by--> Evidence`（`support` ∈ support/contradict/partial_support/uncertain）
- `Evidence --extracted_from--> Source`
- `Evidence --located_at--> Locator`
- `Claim --cites--> Citation`
- `Verification --verifies--> Claim / Evidence`

**关键约束**
- 置信度（`confidence`）与验证状态（`status`）**分列存储**，不合并。
- 证据保留原始 `quote` + `quote_sha256` + 定位信息。
- DOI/作者/标题仅来自调用方传入并标注验证来源（`doi_source`、`doi_verification`），服务层**不生成、不推断**。

---

## 5. 验证规则（P4）——服务层强制

`EvidenceGraphService.verify_evidence` 对 `verified` 施加硬约束，违反即抛 `VerificationError`，**无法伪造**：

1. **自声明不成立**：方法不在 `REAL_VERIFICATION_METHODS`（`crossref_doi/openalex_doi/quote_present/page_check/manual_review`）内 → 拒绝 `self_declared`。
2. **无原始文献不得 verified**：证据未 `link_evidence_source` → 拒绝。
3. **定位缺失必须显式标记**：证据无 locator → 拒绝 `verified`，要求记录 `partially_verified` + locator gap。
4. **DOI 必须经注册机构核验**：`crossref_doi/openalex_doi` 要求所连 Source 的 `doi_verification='verified'`；模型生成的 DOI 不等于真实 DOI。
5. **页码/引文必须可查**：`quote_present` 需在给定 `page_text` 中真实包含引文；`page_check` 需 locator 含真实页码。

五状态严格区分：`unverified` / `partially_verified` / `verified` / `contradicted` / `unverifiable`。
论点状态由**已存储的验证记录推导**（`claim_verification_status`），不采信任何自声明字段。

### 迁移原子性修复（实现中发现并修复）
实测：Python `sqlite3` 默认自动提交 DDL，原 `with conn:` 在 v12 中途失败时**留下半成品表**。改为显式 `BEGIN` 后，失败版本完整回滚（集成测试 `test_migration_failure_rolls_back` 验证）。此为保证“迁移失败回滚”验收项的必要修复。

---

## 6. 数据兼容性验证（真实数据库操作）

旧 `EvidenceLedger`（JSON 存于 `thesis_documents`）在启动/迁移时**回填**到 v12 图：
- 原始 body **原样保留**于 `legacy_evidence_claims` 并标记 `mapped`，无法映射的行记为 `unmapped`，**绝不静默丢弃**。
- 回填行 `created_by='legacy:migration'`、DOI 一律 `unverified`，**迁移后不伪造为已验证**。
- 回填**幂等**：重复执行不产生重复节点/边。

---

## 7. 测试命令与原始结果

命令（全部使用真实 SQLite，非静态 JSON）：
```
.venv/Scripts/python.exe -m pytest tests/unit/test_evidence_graph.py tests/integration/test_evidence_graph_integration.py -q -p no:cacheprovider -p no:tmpdir
```

**原始结果**（完整日志见 `_rf_rc61_evidence_tests.log`）：
```
..........................................                               [100%]
42 passed in 3.88s
```

**回归验证**（既有相关测试，确认未破坏 RC1–RC5.1 兼容）：
```
.venv/Scripts/python.exe -m pytest tests/unit/test_store.py tests/unit/test_thesis_core.py tests/unit/test_conversation_store.py -q
31 passed
.venv/Scripts/python.exe -m pytest tests/unit/test_evidence_graph.py tests/integration/test_evidence_graph_integration.py tests/unit/test_store.py tests/unit/test_thesis_core.py -q
67 passed
```

**真实数据库操作证据**（完整输出见 `_rf_rc61_db_evidence.log`）：
```
claims rows 1
sources rows 1
evidence rows 1
verif rows verified
fullyTraced True doi 10.2000/real page 42
claim status verified
```
证明实体、边、验证记录确实落库，且 Claim 可端到端追溯到 DOI + 页码。

**测试覆盖**（42 项）：Claim/Evidence/Source 创建查询、Claim-Evidence 关系、Evidence-Source 关系、Locator 定位、完整溯源、重复实体/重复关系、不存在 ID、非法关系、未验证禁止标 verified、迁移成功、迁移失败回滚、旧数据兼容、重复迁移幂等、并发写入一致性。

---

## 8. 已知无关问题（未修复，非本阶段范围）

`tests/unit/test_rc5_harness_reliability.py` 有 13 项失败，根因是**未提交的 RC5.1 测试**里 `FakeAgentRunner.start()` 签名缺少 `dag_id` 参数，与 `dag_scheduler` 调用不匹配：

```
TypeError: FakeAgentRunner.start() got an unexpected keyword argument 'dag_id'
```

经隔离验证：该失败在移除本阶段全部改动后**仍然存在**，与 Evidence Graph 无关。属既有未提交工作的内部不一致，**未在本阶段修复**（避免越界改动 RC5.1 测试）。

---

## 9. 验收矩阵

| # | 验收标准 | 状态 | 证据 |
|---|---|---|---|
| 1 | Schema 迁移成功 | **PASS**（v12） | `test_schema_12_applied_with_evidence_tables` |
| 2 | 原有数据库数据完整保留 | **PASS** | v11 表经 `test_existing_rc51_cost_guard_tables_preserved`；旧数据 `test_legacy_ledger_backfilled_not_dropped` |
| 3 | 实体和关系可真实持久化 | **PASS** | `_rf_rc61_db_evidence.log` 真实库行计数 |
| 4 | Claim 完整追溯到原始 Source | **PASS** | `test_full_claim_to_source_trace`（fullyTraced=True） |
| 5 | 验证状态受服务层约束 | **PASS** | 6 项验证规则测试（`test_self_declared_cannot_be_verified` 等） |
| 6 | 旧 EvidenceLedger 调用方兼容 | **PASS** | `test_old_evidence_ledger_callers_still_work` |
| 7 | 单元 + 集成测试全部通过 | **PASS** | 42 passed；回归 67 passed |
| 8 | 未修改 RC1–RC5.1 既有工作 | **PASS** | 仅增量扩展；RC5.1 成本防护表保留 |
| 9 | 无虚构 DOI/页码/作者/来源/验证 | **PASS** | 服务层不生成、不推断；验证需真实证明 |

**总体判定：PASS**（含一项有意的版本号偏差说明，见 §3.1）。

---

## 10. 未解决问题 / 后续

- **版本号偏差**：证据图为 v12（非任务书字面的 v11），因 v11 已被 RC5.1 占用，属保护性调整。
- **RC5.1 测试签名不匹配**：13 项既有失败，非本阶段范围，未修复（见 §8）。
- 本阶段**未**开发 RC6 多 Agent 工作流、未改 Provider Gateway / DeepSeek 配置 / 前端，按要求停止于此。

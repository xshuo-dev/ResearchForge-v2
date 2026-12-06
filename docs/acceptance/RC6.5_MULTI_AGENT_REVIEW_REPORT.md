# RC6.5 — Multi-Agent Academic Review 验收报告

- **阶段**：RC6.5（多 Agent 学术交叉审稿）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph、RC6.2 Literature Verification、RC6.3 PDF Extraction、RC6.4 Claim Verification
- **设计**：`docs/architecture/RC6.5_MULTI_AGENT_REVIEW_DESIGN.md`

## 0. 工作区保护确认

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（RC1 基线，未变） |
| `git branch --show-current` | `fix/thesis-workspace-delivery-rc1`（未变） |
| 未创建 commit | 是（全程无 `git commit`） |
| RC1–RC6.4 既有工作 | 未修改、未覆盖、未删除 |
| Schema v11–v14 | 保留，本阶段新增 **v15**（纯增量） |
| 动作 | 无 `git reset` / `git clean` / 强制回滚 / 删除文件 |

RC6.5 未修复 RC5.1 `tests/unit/test_rc5_harness_reliability.py` 的 13 项既有失败（范围外）。

## 1. 修改文件清单

### 新增
- `runtime/thesis/review_engine.py` — 多 Agent 学术审稿引擎（5 角色、审稿 DAG、并行执行、冲突检测、严重度分级、持久化）。
- `tests/unit/test_review_engine.py` — 单元测试（10 项，离线确定性）。
- `tests/integration/test_multi_agent_review_integration.py` — 集成测试（10 项，真实 PDF 证据 + 真实库）。
- `docs/architecture/RC6.5_MULTI_AGENT_REVIEW_DESIGN.md` — 设计文档。
- `docs/acceptance/RC6.5_MULTI_AGENT_REVIEW_REPORT.md` — 本报告。
- `docs/roadmap/RESEARCHFORGE_MASTER_DEVELOPMENT_PLAN.md`、`docs/roadmap/RESEARCHFORGE_RELEASE_TRACKER.md` — 长期路线图（见 §10）。

### 修改
- `runtime/sidecar/store.py` — 新增 **v15 迁移**（`review_runs` / `review_findings` / `review_conflicts` 三表，纯增量）；`SCHEMA_VERSION = 15`。

## 2. P1 审计结论

复用现有多 Agent 基础设施，未重复建设：
- `runtime/harness/dag_scheduler.py`：真实 DAG 调度（状态机、并行、取消传播）。
- `runtime/harness/agent_registry.py`：10 个真实 agent 定义，含 `reviewer-agent`。
- `runtime/thesis/evidence_graph.py`：Claim/Evidence/Source/Locator 真实查询。
- `runtime/thesis/claim_verifier.py`：RC6.4 确定性判定，证据/方法/数据审稿器复用其结论。

**设计决策**：审稿判定建立在**真实证据图数据**上（确定性、可溯源、可离线测试），而非模型自由发挥。模型驱动的规划/审稿路径（真实模型调用）单独保留，但**与 RC6.4 一致，因 API 凭据/端点不匹配而 BLOCKED**，未伪造。

## 3. 审稿角色与审稿 DAG

| 角色 | 审查焦点 | 数据来源 |
|---|---|---|
| Review Orchestrator | 编排、聚合、冲突检测、严重度、最终报告 | 各审稿器产出 |
| Literature Reviewer | 来源可信度、DOI 核验、引用完整性 | `Source.doi_verification` |
| Evidence Reviewer | 证据覆盖率、定位完整性、claim 支持链 | Claim/Evidence/Locator |
| Methodology Reviewer | 论点断言合理性、因果/全称断言风险 | Claim + RC6.4 判定 |
| Data Reviewer | 数值/统计一致性 | Claim/Evidence 数值比对 |

审稿 DAG：4 个专业审稿器**独立并行**执行（互不依赖，各自在图快照上工作，不共享可变状态），最后由 Orchestrator 聚合。符合"专业 Agent 独立审查 + 并行执行"。

## 4. 严重度与冲突检测

- **严重度**：`critical` / `major` / `minor` / `info`，写入每个 finding。
- **冲突检测**：同一 claim 上，若证据审稿器或数据审稿器给出否定结论（critical/major），而其他审稿器对同一 claim 也有意见，记为 `conflict`，状态 `open`，**交人工裁决，不以多数投票决定**。冲突保留双方审稿器与描述。

## 5. 持久化（v15 迁移，纯增量）

- `review_runs`：一次审稿运行（run_id, project_id, paper_ref, state, reviewer_count, finding_count, conflict_count, 时间）。
- `review_findings`：每条意见（finding_id, run_id, reviewer, category, severity, message, claim_id, evidence_id, source_id, evidence_ref）。
- `review_conflicts`：冲突（conflict_id, run_id, claim_id, reviewers(JSON), description, state）。

**历史不覆盖**：每次审稿是新 run，finding/conflict 追加。finding 绑定真实 claim/evidence/source ID 与证据原文引用。

## 6. 真实数据库证据

来源：`.work/_rc65_db_evidence.py`（真实 PDF + 真实 SQLite）。

```
SCHEMA_VERSION 15 store 15 integrity ['ok']
runId rvw_abc1202513fe state completed
reviewers 4 findings 3 conflicts 0
dimensions {"methodology-reviewer": "major", "literature-reviewer": "clean", "evidence-reviewer": "critical"}
```

审稿意见（真实行）：
```
FINDING methodology-reviewer  major    assertion_not_established  claim=clm_d85bbeccb2b3 src=src_pdf_e060cfeac968
    msg: claim makes a strong assertion (causal) that the evidence does not fully establish
FINDING literature-reviewer    info     source_unverified          claim=clm_d85bbeccb2b3 src=src_pdf_e060cfeac968
    msg: source src_pdf_e060cfeac968 is not registry-verified (doi_verification=unverified)
FINDING evidence-reviewer      critical evidence_missing           claim=clm_8aef77e7688a
    msg: claim has no evidence support: 'All systems always scale linearly without any exception.'
```

**`review_runs` 原始行**：
```
('rvw_abc1202513fe', 'proj', 'paper.md', 'completed', 4, 3, 0, '2026-11-26T16:12:42+08:00', '2026-11-26T16:12:42+08:00')
```
**`review_findings` 原始行**（reviewer, category, severity, claim_id, source_id）：
```
('methodology-reviewer', 'assertion_not_established', 'major', 'clm_d85bbeccb2b3', 'src_pdf_e060cfeac968')
('literature-reviewer', 'source_unverified', 'info', 'clm_d85bbeccb2b3', 'src_pdf_e060cfeac968')
('evidence-reviewer', 'evidence_missing', 'critical', 'clm_8aef77e7688a', '')
```

每条 finding 均绑定真实 claim_id / source_id，证据审稿器对强断言的无证据 claim 判为 critical。冲突场景在集成测试中验证（数值冲突 → conflict，状态 open，保留多审稿器）。

## 7. 测试结果

### RC6.5 专项
命令：`.venv\Scripts\python.exe -m pytest tests/unit/test_review_engine.py tests/integration/test_multi_agent_review_integration.py -q -p no:cacheprovider -p no:tmpdir`

```
20 passed
```
- **单元（10）**：严重度校验、运行+意见持久化、意见引用真实实体、文献/证据/方法审稿器各自行为、并行与串行结果一致、历史追加、未知运行报错、维度汇总、无 claim 标记。
- **集成（10，真实 PDF 证据 + 真实库）**：四审稿器运行、意见引用真实证据、文献审稿器标记未核验来源、方法审稿器标记因果断言、证据审稿器标记无证据 claim、数据审稿器标记数值矛盾、冲突检测不投票、历史追加、v15 Schema 与完整性、冲突 reviewers JSON 往返。

### 回归
命令：`tests/unit/test_review_engine.py ... tests/integration/test_multi_agent_review_integration.py tests/unit/test_evidence_graph.py tests/integration/test_evidence_graph_integration.py tests/integration/test_pdf_evidence_extraction.py tests/unit/test_pdf_extractor.py tests/unit/test_claim_verifier.py tests/integration/test_claim_verification_integration.py`

```
117 passed
```
命令：`tests/unit/test_store.py tests/unit/test_literature_verify.py tests/integration/test_literature_verification_integration.py tests/unit/test_thesis_core.py`

```
54 passed
```
（含 RC6.2 真实 API 测试，本次通过。RC6.5 仅新增 v15 纯增量迁移，未改动 RC1–RC6.4 逻辑。）

## 8. 真实模型 / 真实外部 API

- **真实模型审稿路径：BLOCKED。** 与 RC6.4 相同的环境限制（ARK 凭据与 DeepSeek 端点不匹配，401/404），适配需改官方 API 配置，超出 RC6.5 范围。本阶段未引入任何模型调用，未伪造。
- **真实外部 API**：RC6.5 本身不调用外部 API；回归中的 RC6.2 Crossref 真实测试通过。
- **离线确定性审稿：PASS**，不依赖网络，审稿意见全部基于真实证据图数据。

## 9. 失败场景测试

- 未知审稿运行 → `ReviewError`。
- 非法严重度 → `ReviewError`（ReviewFinding 构造校验）。
- 审稿器内部异常 → 捕获并记为该审稿器的 critical finding，不丢失其他审稿器结果。
- 无 claim → 文献审稿器记 `no_claims` major finding。
- 无证据的强断言 claim → 证据审稿器记 critical。

开发中修复的缺陷（均已修复并测试，无遗留）：`_create_run` 未提交事务导致后续 `transaction()` 重复 BEGIN → 改为立即提交；清理未使用导入/辅助函数。

## 10. PASS / PARTIAL / BLOCKED 验收矩阵

| 验收项 | 结果 | 依据 |
|---|---|---|
| 审稿任务 DAG + 专业 Agent 独立审查 | PASS | 4 审稿器独立并行，审稿 DAG 语义 |
| 并行执行 | PASS | `test_parallel_and_serial_match`，结果一致 |
| 结果持久化 | PASS | v15 三表，真实行导出 |
| 冲突检测（不投票） | PASS | 集成测试冲突场景，状态 open |
| 证据引用 | PASS | finding 绑定真实 claim/evidence/source + 原文引用 |
| 严重度分级 | PASS | critical/major/minor/info，写入每条 finding |
| 最终审稿报告 | PASS | `get_review` 返回维度汇总 + findings + conflicts |
| 审稿意见保留原始证据和来源 | PASS | evidence_ref + source_id |
| 不以简单多数投票决定学术事实 | PASS | 冲突交人工裁决，不投票 |
| 单元测试 | PASS | 10 passed |
| 集成测试（真实 PDF 证据 + 真实库） | PASS | 10 passed |
| 回归测试 | PASS | 117 + 54 passed |
| 离线确定性审稿 | PASS | 不依赖网络 |
| 真实模型审稿路径 | **BLOCKED** | 环境凭据/端点不匹配，未伪造 |
| 未修改 RC1–RC6.4 既有工作 | PASS | v11–v14 保留，HEAD 不变 |

**总体结论：多 Agent 学术审稿引擎（确定性、证据溯源）PASS；真实模型审稿路径 BLOCKED（环境限制，未伪造）。**

## 11. 范围边界

- 未引入模型调用；未改动 Provider Gateway / DeepSeek 配置。
- 未开发 RC6.6 及后续；未修复 RC5.1 既有 13 项测试失败。
- 未创建任何 Git commit；RC1–RC6.4 既有工作全部保留。

**本阶段完成，进入 RC6.6。**

# ResearchForge Architecture Audit

- **审计类型**：Architecture & Ecosystem Audit（只读）
- **审计日期**：2026-11-27
- **审计基线**：`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
- **分支**：`fix/thesis-workspace-delivery-rc1`
- **RC1 基线**：`02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（仍为当前 HEAD 的祖先）
- **审计范围**：A1 Core、A2 DSH、A3 开源生态、A4 目标架构、A5 决策与路线
- **结论口径**：`IMPLEMENTED` / `PARTIALLY_IMPLEMENTED` / `DOCUMENTED_ONLY` / `NOT_IMPLEMENTED` / `NOT_VERIFIED`

> 本次审计没有修改生产代码、测试代码、数据库或 Schema；没有安装插件、升级 DSH、改变 Runtime 配置或创建 Commit。工作区原有的 21 个已修改跟踪文件和 137 个未跟踪文件全部保留。唯一新增内容是本目录下的 6 份审计文档。

## 0. 执行前保护快照

```text
branch: fix/thesis-workspace-delivery-rc1
HEAD:   ca595a5e34167f423c8aa1b764c03aa54b8dae1a
RC1 baseline ancestor: YES
modified tracked files: 21
untracked files: 137
```

已修改的跟踪文件（保留原状）：

```text
apps/desktop/src-tauri/src/lib.rs
apps/desktop/src/client.ts
apps/web/src/main.tsx
packages/contracts/python/rf_contracts/__init__.py
packages/contracts/ts/client.ts
packages/contracts/ts/index.ts
packages/contracts/ts/types.ts
packages/workbench-ui/src/Workbench.tsx
packages/workbench-ui/src/components/pages/Models.tsx
packages/workbench-ui/src/lib/icons.tsx
packages/workbench-ui/src/lib/nav.ts
pytest.ini
runtime/adapters/openhands/adapter.py
runtime/adapters/openhands/events.py
runtime/harness/agent_runner.py
runtime/research/budget.py
runtime/sidecar/server.py
runtime/sidecar/store.py
runtime/supervisor/state.py
runtime/thesis/__init__.py
runtime/thesis/literature.py
```

未跟踪文件主要集中在 `docs/audit/`（35）、`docs/acceptance/`（20）、`tests/integration/`（14）、`tests/unit/`（13）、`runtime/thesis/`（9）、`docs/github/`（6）、`runtime/harness/`（6），以及若干临时诊断脚本/文本。审计没有清理、移动或删除任何一项。

## 1. 审计方法与证据标准

1. 先核对 Git 状态、分支、HEAD 与 RC1 基线祖先关系。
2. 以真实代码、真实接口、真实测试和本机安装包为依据，不以文件名或 README 推断功能。
3. DSH 以本机安装的 `@deepseek-ai/dsh@0.1.5-rc.1` 及其 `node_modules` 源码为主，另以 `%TEMP%\dsh-audit\deepseek-harness`（`0.2.3-alpha.2`）作为上游方向参考。
4. 开源项目通过 `git ls-remote` 确认仓库存在，通过 `LICENSE`/`README`/`pyproject.toml`/`package.json`/`commits/<branch>.atom` 核对许可证、技术栈与最近活动。
5. 未实际执行或无法复核的结论一律标 `NOT VERIFIED`，不把网络失败当成“不存在”，也不把设计稿当成实现。

## 2. A1：ResearchForge Core 现状

### 2.1 实际系统形状

当前产品主路径是 **Python Sidecar + 本地 SQLite + OpenHands SDK 执行循环**：

```text
UI / Contracts
      |
runtime/sidecar (HTTP, loopback token, SQLite Store)
      |
runtime/harness (AgentRunner, DagScheduler, ResearchDirector, policy)
      |
runtime/adapters/openhands (OpenHands SDK -> rf.task.event.v1)
      |
runtime/thesis (Evidence Graph / Literature / PDF / Claim / Review / Quality / Revision)
runtime/research (workflow, budget, verifier, skills)
runtime/ops (release, backup/restore)
```

关键装配点见 `runtime/sidecar/server.py:134`（`AgentRunner`）、`:151`（`EvidenceGraphService`）、`:152`（`ResearchProjectService`）、`:155`（`ReleaseService`）、`:167`（`DagScheduler`）、`:174`（`ResearchDirector`）。

### 2.2 模块清单与真实状态

| 模块 | 主要代码 | 规模 | 实际状态 | 证据与判断 |
|---|---|---:|---|---|
| Agent Runtime | `runtime/adapters/openhands/adapter.py` | 421 行 | `IMPLEMENTED`（依赖 OpenHands SDK） | `adapter.py:127` 直接 `from openhands.sdk import LLM, Agent`；`:171` 创建 `LocalConversation`；`:230` `run_prompt` |
| Agent Runner | `runtime/harness/agent_runner.py` | 805 行 | `IMPLEMENTED` | `:20` 导入 `OpenHandsRuntimeAdapter`；`:232` 将其设为默认 `adapter_factory`；`:266` `start(...)`；`:749/:759/:866` approve/cancel/shutdown |
| DAG Scheduler | `runtime/harness/dag_scheduler.py` | 832 行 | `IMPLEMENTED`，但运行态部分在内存 | `:79` `start_run`；`:143` DAG 校验；`:186` `reconcile_orphaned_runs`；`:645` 重试；`:774` 取消 |
| Task Lifecycle | `runtime/supervisor/state.py` + `store.py` | — | `IMPLEMENTED` | `tasks/runs/events/approvals` 表；状态机与终止态保护 |
| Claim Verification | `runtime/thesis/claim_verifier.py` | 542 行 | `IMPLEMENTED`（确定性规则）；真实模型路径 `NOT_VERIFIED` | `:231` `analyze_claim_evidence`；`:429` `ModelClaimAnalyzer`；`:529` `ClaimVerificationService` |
| Project Management | `runtime/thesis/project_manager.py` | 729 行 | `IMPLEMENTED` | `:90` `ResearchProjectService`；`:101` create；`:557` export；`:608` import；`:763` snapshot；`:783` restore |
| Literature Management | `runtime/thesis/literature.py` | 493 行 | `IMPLEMENTED` | `:30-31` Crossref/OpenAlex API；`:229` `Crossref`；`:313` `OpenAlex`；`:394` `Arxiv` |
| Evidence Management | `runtime/thesis/evidence_graph.py` | 1061 行 | `IMPLEMENTED` | `:232` service；`:275/:324/:441/:505/:564/:583/:637/:908/:965/:987` 核心方法 |
| Thesis Workspace | `runtime/thesis/service.py` | 524 行 | `IMPLEMENTED` | 章节、文档、导出、claims/comments、模板；`ThesisService.create` 先校验 `projects` 再写 `thesis_projects` |
| Document Generation | `runtime/thesis/docx.py`、`writing.py` | 347 / 8 KB | `PARTIALLY_IMPLEMENTED` | DOCX/Markdown/HTML 真实生成；模型写作路径依赖 provider，真实模型 `BLOCKED` |
| SQLite Schema | `runtime/sidecar/store.py` | 2632 行 | `IMPLEMENTED`，`SCHEMA_VERSION = 22` | `store.py:64`；迁移 `:86` 起；`migrate` `:1086` |
| Migration System | `runtime/sidecar/store.py` | — | `IMPLEMENTED` | 每个版本独立事务；支持 up/down；`v12` 后回填 legacy EvidenceLedger；幂等 |
| Release Service | `runtime/ops/release.py` | 253 行 | `IMPLEMENTED` | `:68` `ReleaseService`；manifest/health/metrics/preflight/backup/restore |
| Backup / Restore | `runtime/sidecar/store.py`、`runtime/ops/release.py` | — | `IMPLEMENTED` | `store.backup` `:1138`；`store.restore_from` `:1151`；`backup_runs` 留痕；测试通过 |

### 2.3 数据模型与 Schema v22

`SCHEMA_VERSION = 22`，迁移键覆盖 1–22。主要表族：

- **工作区/任务/事件**：`projects`、`tasks`、`runs`、`events`、`artifacts`、`approvals`、`settings`。
- **论文工作区**：`thesis_projects`、`thesis_chapters`、`thesis_documents`。
- **多 Agent/DAG**：`dag_runs`、`dag_nodes`。
- **成本与模型**：`model_pricing`、`llm_call_log`、`budget_ledger`、`budget_state`。
- **Evidence Graph（v12）**：`evidence_claims`、`evidence_sources`、`evidence_segments`、`evidence_locators`、`evidence_citations`、`evidence_claim_evidence`、`evidence_evidence_source`、`evidence_evidence_locator`、`evidence_verifications`、`legacy_evidence_claims`。
- **验证与质量（v14–v16）**：`claim_verifications`、`review_runs`、`review_findings`、`review_conflicts`、`quality_runs`、`quality_scores`。
- **工作流与修订（v17–v18）**：`workflow_runs`、`workflow_steps`、`workflow_approvals`、`revision_runs`、`revision_actions`、`revision_versions`。
- **项目管理（v19–v21）**：`project_phases`、`project_milestones`、`project_logs`、`project_collection_items`、`project_snapshots`。
- **发布运维（v22）**：`backup_runs`。

**项目实体的真实关系**：`projects` 是权威项目行，`ResearchProjectService.create_project` 调用 `store.add_project`（`store.py:1356`）生成 `prj_*`。`ThesisService.create(project_id, ...)` 先调用 `store.get_project(project_id)`，再写 `thesis_projects`，所以 `thesis_projects.project_id` 与 `projects.project_id` 是同一 ID 命名空间，而不是两个独立项目。但 `thesis_projects` 没有到 `projects` 的外键约束，存在“论文元数据行存在、项目行被删/迁移不一致”的软链接风险。

### 2.4 迁移机制的真实行为

- 每个版本一个事务：`migrate()` 在 `with self.conn` 内显式 `BEGIN`，执行该版本全部 up SQL 后才写 `schema_migrations`；失败时整个版本回滚（`store.py:1086` 起）。
- 支持降级：`current > target` 时按版本执行 `down` 并删除迁移记录。
- 幂等：`schema_migrations` 记录最大版本；重复启动只补缺失版本。
- 旧 EvidenceLedger 兼容：`v12` 后调用 `_backfill_evidence_graph()`，把 `thesis_documents.kind='claim'` 的旧 JSON 映射到图；无法可靠映射的保留原始记录并标记，不伪造验证（`store.py:1030`、`backfill_legacy_evidence` `evidence_graph.py:1027`）。
- 启动保护：已有非空数据库先 `PRAGMA quick_check`；损坏时拒绝启动而不是新建空库（`store.py:1042` 附近）。

### 2.5 验证真实性约束

`EvidenceGraphService.verify_evidence`（`evidence_graph.py:637`）在 `status == "verified"` 时调用 `_assert_verifiable`（`:693`），强制：

1. 方法必须是 `REAL_VERIFICATION_METHODS`，模型自声明方法不能产生 `verified`；
2. 证据必须关联原始 `Source`；
3. DOI 方法要求 `Source.doi_verification == "verified"`；
4. 页码/引文/人工方法要求可靠 `Locator`；
5. `quote_present` 必须在提供的页文本中真实出现；
6. `manual_review` 必须有审阅人。

文献侧 `runtime/thesis/literature_verify.py` 区分 `VERIFIED / PARTIALLY_VERIFIED / METADATA_CONFLICT / NOT_FOUND / UNVERIFIABLE / SOURCE_UNAVAILABLE`（`:37-50`），并明确“网络失败不等于文献不存在”。这满足 RC6.2 的核心真实性约束。

### 2.6 A1 关键发现

**已有能力（强项）**

- 领域数据模型完整：Claim/Evidence/Source/Locator/Citation/Verification 与项目、论文、质量、修订、发布表均在 SQLite 中真实持久化。
- 验证约束是代码强制，不是 UI 提示；`verified` 不能由模型自声明。
- 迁移有事务、回滚、幂等和 legacy 回填；备份/恢复有 `backup_runs` 留痕和完整性检查。
- 项目管理（RC9）复用现有 `projects` 与论文工作区，不重复实现证据/修订能力；导出/导入/快照/恢复均有服务层。

**缺口与耦合**

1. **Runtime 抽象缺失**：设计文档 `docs/architecture/v2/RUNTIME_ADAPTER_DESIGN.md` 提出 `AgentRuntime` 7 方法，但 `runtime/harness/runtime_adapter.py` 不存在（`Test-Path` 为 `False`），`AgentRunner` 直接依赖具体 `OpenHandsRuntimeAdapter`。这是当前最大的架构耦合。
2. **无真正的 Native fallback**：产品默认执行路径就是 OpenHands SDK（`agent_runner.py:232`），不是自研 Agent Loop；如果 OpenHands SDK 不可用，当前没有第二条内置执行路径。DSH 没有被接入，因此“DSH 不可用”不会影响当前路径，但“完全自主的 Native Runtime”尚未实现。
3. **DAG 运行态在内存**：`DagScheduler._runs` 保存运行图与线程；崩溃恢复依赖 `reconcile_orphaned_runs` 把未完成节点标为中断，而不是从 checkpoint 续跑。
4. **Model Gateway 较薄**：`runtime/llm_provider.py` 只解析单一 provider/base_url/model/key；没有 provider registry、按请求路由、跨 provider fallback。成本控制 `CostGuard` 较完整，但只覆盖经过它的调用。
5. **项目级权限未实现**：RC9 的“隔离”主要是 project_id/文件根/服务层校验；没有用户、角色、租户或 API 级 RBAC。
6. **可选依赖不可复现**：当前环境缺少 `reportlab`、`matplotlib`、`langgraph.checkpoint.sqlite`，导致全量 unit 不能一次跑完（详见第 5 节）。

## 3. A2：DSH 技术审计

### 3.1 本机安装事实

```text
path:    C:\Users\<user>\AppData\Roaming\npm\node_modules\@deepseek-ai\dsh
version: 0.1.5-rc.1
CLI:     dsh 0.1.5-rc.1
Node:    v24.15.0
license: MIT
runtime packages under dsh/node_modules/@deepseek-ai: 239
```

同时存在上游源码克隆：

```text
%TEMP%\dsh-audit\deepseek-harness
version: 0.2.3-alpha.2
HEAD:    4b399c39
```

**结论**：审计以本机安装的 `0.1.5-rc.1` 为运行事实，以 `0.2.3-alpha.2` 为上游方向参考；两者不能混为一谈。DSH 仍是 developer preview，存在不兼容变更风险。

### 3.2 正式外部接口

| 接口 | 形态 | 能做什么 | 不能做什么 |
|---|---|---|---|
| ACP | JSON-RPC over stdio，`dsh-acp` | `initialize`、`session/new`、`session/list`、`session/resume`、`session/close`、`session/set_config_option`、`session/prompt`、`session/cancel`、`session/update`、`session/request_permission` | 不支持 `session/load`、删除、fork、transcript replay、additional directories；MCP 只桥接 tools，不支持 resources/prompts |
| SDK stdio | `dsh-sdk-app` / `dsh-sdk-jsonrpc-server` | 以 stdio JSON-RPC 驱动 SDK profile | 具体方法以 SDK 协议包为准，未在本审计中做端到端调用 → `NOT_VERIFIED` |
| Headless CLI | `dsh --profile headless "..."` | 脚本化一次性执行 | 不适合作为长期项目状态权威 |
| Plugin CLI | `dsh plugin add` 等 | 安装/管理 Cordis 插件 | 插件生态版本绑定强，不能盲目安装 |
| Web | `dsh web` | 浏览器 UI | 不是 ResearchForge 的领域 UI |

ACP 的关键事实来自本机包 README：`...\dsh-acp\README.md`。它明确说明：一个连接可并发多个 session；session 可跨进程重启 list/resume/close；prompt 一次一个；权限请求是 one-shot；模型选择是 opaque provider/model 选项；`session/close` 会做 quiescent cancellation、update drain、descendant disposal、persistence flush。

### 3.3 可复用能力（包级证据）

| 能力 | 本机包 | 版本 | 价值 | 集成判断 |
|---|---|---|---|---|
| Agent Loop | `dsh-agent-loop` | 0.1.5-rc.2 | turn = model → stream → tools → durable history | 可复用，但必须进程级 |
| Token 计量 | `dsh-token-meter` | 0.1.5-rc.2 | replay-aware token measurement | 作为遥测/对账，不替代 RF CostGuard |
| MCP 客户端 | `dsh-mcp-client` | 0.1.5-rc.2 | stdio/Streamable HTTP，tools 注册为 `mcp__server__tool` | 可复用；仅 tools |
| Skills | `dsh-skill`、`dsh-skill-filesystem`、`dsh-tool-skill` | 0.1.5-rc.2 | 多源 skill registry、按需加载、去重 | 可参考/适配，不能直接接管 RF 的授权模型 |
| 模型服务 | `dsh-llm`、`dsh-llm-deepseek`、`dsh-llm-pi-ai`、`dsh-llm-retry` | 0.1.5-rc.2 | provider-neutral stream、DeepSeek 直连、pi-ai 多 provider、重试 | 可复用为执行层模型通道；RF 保留自己的凭据/成本/路由权威 |
| 会话持久化 | `dsh-session*` 系列 | 0.1.5-rc.2 | JSONL/事件日志、projection、query-sqlite、telemetry-otel | 可镜像事件；不能替代 RF SQLite |
| 沙箱/授权 | `dsh-sandbox*`、`dsh-authorization`、`dsh-user-approval` | 0.1.5-rc.2 | 进程沙箱 seam、Windows ACL、授权/审批 | 可复用执行隔离；RF 仍需自己的工具授权策略 |
| 子 Agent/工作流 | `dsh-subagent*`、`dsh-workflow`、`dsh-workflow-worker-thread` | 0.1.5-rc.2 | 多 Agent 委派、持久工作流 | 远期可选；RC5 的领域 DAG 先保留 |
| 超时/重试 | `dsh-timeout`、`dsh-llm-retry`、`dsh-tool-call-timeout-policy` | 0.1.5-rc.2 | deadline、重试策略 | 可在执行层复用 |

源码级补充（本机安装包）：

- `dsh-agent-loop/lib/types/index.d.ts` 明确其职责是创建 scoped `ReactLoopAgents`、发布到 agent/session registry，并拥有 ordered teardown；这与其 README 的 turn/step/tool 循环描述一致。
- `dsh-acp/lib/types/session.d.ts` 暴露 `prompt()`、`cancel()`、session 生命周期与取消信号；`dsh-acp/README.md` 明确 `session/new/list/resume/close` 与 `session/update`。
- 这些证据支持“可复用”，但不支持“直接 import 到 Python”；集成仍必须是 ACP/SDK 进程边界。

### 3.4 集成边界

**必须正式接口调用**：

- ACP（JSON-RPC stdio）或 SDK stdio；
- headless CLI 仅用于探针/脚本；
- 插件通过 `dsh plugin` 管理，不由 Python 直接 import。

**依赖内部实现、不应直接依赖**：

- `ctx.agents`、`ctx.tokenMeter`、`ctx.llm`、`ctx.skills`、`ctx.sessionPersistence` 等 Cordis service；
- DSH 的 session 文件格式、事件 raw payload、插件内部 hook；
- DSH 的 provider 配置/凭据解析细节。

**语言栈事实**：DSH 是 Node/TypeScript + Cordis；ResearchForge 是 Python。任何“代码级复用”都会引入跨语言运行时和打包负担。正确方式是 **进程/服务级适配**，不是 Python import。

### 3.5 DSH 的真实限制

- developer preview，版本漂移大；本机 CLI `0.1.5-rc.1` 与嵌套包 `0.1.5-rc.2`、上游 `0.2.3-alpha.2` 已存在差异。
- ACP 是 automation-only，不提供 DSH 专属展示、plan/todo/terminal 视图；不适合作为 ResearchForge 的完整 UI 后端。
- ACP 无删除、fork、transcript replay；若 RF 需要“论文版本分支/审稿分支”，必须由 RF 自己建模。
- MCP 只桥接 tools；若 RF 依赖 MCP resources/prompts，需要自行保留现有 MCP 层。
- 插件生态常强绑定 DSH `0.2.2-rc.5` 等版本；在 `0.1.5-rc.1` 上不能假定兼容。

## 4. A3 摘要

详细评估见 `RESEARCHFORGE_OPEN_SOURCE_EVALUATION.md`。结论先行：

- **Docling**：最值得优先试点的 Python 文档解析器（MIT、活跃、Python）。
- **GROBID**：适合作为可选的 Java/TEI 服务，强在 header/reference/citation context 与坐标；部署成本高于 Docling。
- **PaperQA2**：适合提取 agentic RAG / 证据问答设计，不建议整体替换 RF 的 Evidence Graph。
- **Zotero / Zotero MCP**：适合作为可选文献库连接器；Zotero 本体 AGPL，54yyyu 为 MIT+AGPL 混合，kujenga 为 MIT。
- **OpenAlex / Semantic Scholar / Crossref**：作为外部 API 使用；不要把仓库代码当依赖。OpenAlex 代码仓库无 LICENSE 且 2023 年后不活跃；S2 的 `s2-folks` 已声明 2025-01 起不维护。
- **AI4Paper / OpenDraft**：GitHub 搜索只找到同名用户仓库，未确认官方项目；本阶段 `NOT VERIFIED`，不采用。

## 5. 测试与运行证据

### 5.1 本次实际执行

```text
python -m pytest tests/unit/test_evidence_graph.py \
  tests/unit/test_project_manager.py \
  tests/unit/test_rc5_harness_reliability.py \
  tests/unit/test_release_ops.py \
  tests/integration/test_evidence_graph_integration.py \
  tests/integration/test_project_management_integration.py \
  tests/integration/test_project_isolation_integration.py \
  tests/integration/test_release_ops_routes.py -q

149 passed, 1 warning in 32.58s
```

```text
python -m pytest tests/unit/test_rc5_harness_reliability.py -q
18 passed in 6.84s
```

这两组结果覆盖了 Evidence Graph、项目管理、RC5.1 可靠性、Release/Backup 的关键路径。RC5.1 的 13 项历史失败已不再是问题。

### 5.2 全量 unit 的当前环境限制

```text
python -m pytest tests/unit -q
ERROR tests/unit/test_pdf_extractor.py
ModuleNotFoundError: No module named 'reportlab'
```

排除该模块后：

```text
python -m pytest tests/unit -q --ignore=tests/unit/test_pdf_extractor.py
297 passed, 5 failed, 1 skipped in 62.26s
```

5 个失败均来自当前环境缺少可选依赖：

- `matplotlib`：`runtime/research/skills.py:170` 的 `plot_groups`；
- `langgraph.checkpoint.sqlite`：`tests/unit/test_research_stage.py` 的 LangGraph SQLite saver。

这不是 RC5.1 回归，也不是业务逻辑失败，但说明**当前环境的 Python 依赖不可复现**，全量测试不能宣称 328/328 PASS。审计没有安装依赖（任务禁止安装/升级），因此该缺口保留为 `NOT VERIFIED`。

### 5.3 未验证项

- 真实模型分析（RC6.4/RC6.5）：环境 API 凭据与端点不匹配，`BLOCKED`；不得宣称真实模型验证通过。
- `tests/integration/test_rc5_dag_reliability_e2e.py` 的真实 provider 路径：`NOT VERIFIED`。
- 真实 OCR：`PARTIAL`，仅有扫描检测。
- DSH ACP 端到端调用：本审计只做安装包/源码/README 审计，未启动真实 ACP 会话 → `NOT VERIFIED`。
- 生产安装/升级演练：RC10 报告为 `PARTIAL`。

## 6. A1/A2 审计结论

| 维度 | 结论 | 说明 |
|---|---|---|
| 领域核心独立性 | `PARTIAL` | 项目、证据、文献、论文、质量、修订、发布数据均在 RF 自己的 SQLite/服务层；但 Agent 执行循环依赖 OpenHands SDK |
| 数据主权 | `PASS` | 证据图、项目、任务、事件、成本、版本、备份均在 RF 数据库；DSH 无写权限 |
| Runtime 可替换性 | `FAIL`（当前） | 没有 `AgentRuntime` 接口实现，`AgentRunner` 直接依赖具体 OpenHands 类 |
| DSH 依赖 | `PASS`（无依赖） | `rg` 未发现 `import dsh`/`from dsh`/`@deepseek-ai` 的运行时引用；DSH 只出现在凭据 fallback 与设计文档 |
| DSH 不可用时的可用性 | `PASS`（静态） | 当前路径不需要 DSH；但“自动 fallback”未实现 |
| 测试可复现性 | `PARTIAL` | 关键 149 项通过；全量 unit 因可选依赖缺失不能完整通过 |
| 真实模型/真实外部服务 | `NOT VERIFIED` | 真实模型 BLOCKED；真实网络测试未在本次审计中重跑 |

**总判定：`PARTIAL`。** ResearchForge 已经是一个有真实数据主权和证据约束的科研内核，但还不是“Runtime 可替换”的最终形态；下一步应先补 Agent Execution Contract 与双 Runtime 边界，而不是直接重构领域模块。

## 7. 证据索引

核心代码：

- `runtime/sidecar/store.py`
- `runtime/sidecar/server.py`
- `runtime/harness/agent_runner.py`
- `runtime/harness/dag_scheduler.py`
- `runtime/adapters/openhands/adapter.py`
- `runtime/thesis/evidence_graph.py`
- `runtime/thesis/literature_verify.py`
- `runtime/thesis/claim_verifier.py`
- `runtime/thesis/project_manager.py`
- `runtime/thesis/research_workflow.py`
- `runtime/ops/release.py`

设计/历史文档：

- `docs/architecture/v2/RUNTIME_ADAPTER_DESIGN.md`（设计稿，明确“未落地实现”）
- `docs/audit/ARCHITECTURE_MAPPING.md`
- `docs/audit/DSH_ECOSYSTEM_RESEARCH.md`
- `docs/roadmap/RESEARCHFORGE_MASTER_DEVELOPMENT_PLAN.md`
- `docs/roadmap/RESEARCHFORGE_RELEASE_TRACKER.md`

DSH 本机证据：

- `%APPDATA%\npm\node_modules\@deepseek-ai\dsh\package.json`（`0.1.5-rc.1`，MIT）
- `...\dsh\node_modules\@deepseek-ai\dsh-acp\package.json`（`0.1.5-rc.2`）
- `...\dsh-acp\README.md`（ACP 合约与限制）
- `%TEMP%\dsh-audit\deepseek-harness\package.json`（`0.2.3-alpha.2`）


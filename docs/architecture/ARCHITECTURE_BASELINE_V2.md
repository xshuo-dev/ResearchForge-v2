# ResearchForge 架构基线复核 V2

> 目的：在 V2.0 架构升级前，**以当前代码为准**重新核对运行时、OpenHands/LiteLLM 使用范围、Agent Loop、模型适配/路由、任务/会话管理、工具/Skills/MCP、科研领域服务与测试体系。**不直接沿用既有审计报告的假设。**
> 核对日期：2026-11-26。核对方式：只读源码走查 + 现有测试/文档交叉验证。所有未实际验证项标注 `NOT VERIFIED`。

## 0. 基线结论摘要

- ResearchForge 当前为 **Python 3.12 运行时 + Tauri(Rust) 桌面壳 + React(TS) UI**，核心执行由本地 **sidecar HTTP 服务**承载。
- 存在**两条独立的模型调用路径**：
  1. **直接 `litellm.completion`**（论文撰写、Orchestrator）。
  2. **OpenHands SDK `LLM`**（Agent 执行循环，经 `GuardedLLM` 包装）。
- Agent 循环建立在 **OpenHands SDK** 之上，监督层为自研状态机（`runtime/supervisor/`），事件契约 `rf.task.event.v1`。
- **已具备**与 V2.0 目标高度相关的资产：任务状态机、DAG 调度、工作流 checkpoint、证据图谱、ClaimVerifier、**确定性质量评估器**、成本守卫、LLM 调用日志、模型定价表。
- 已具备**部分** V2.0 目标能力（Durable Task Engine、Quality System、Observability、Model Gateway 的雏形），V2.0 的重点是**抽象、隔离、增强**而非从零建设。

## 1. 当前运行时

| 项 | 现状 | 证据 |
| --- | --- | --- |
| 语言/版本 | Python 3.12.14 (win32) | `runtime/requirements-desktop.txt` 头注释 |
| 运行时载体 | 本地 sidecar HTTP 服务（loopback，per-launch token 鉴权） | `runtime/sidecar/server.py` 头部 + `_authorised()` |
| 桌面壳 | Tauri(Rust)，`src-tauri/src/{runtime,sidecar,store,workspace}.rs` | `apps/desktop/src-tauri/` |
| UI | React + Vite + TS，共享组件库 | `packages/workbench-ui/src/`、`apps/web/src/` |
| 云端控制面 | FastAPI + PostgreSQL | `apps/api/main.py`、`runtime/cloud/` |
| 依赖闭包 | 194 个发行版（桌面） | `runtime/requirements-desktop.txt` |

**鉴权**：sidecar 每请求校验 `X-RF-Token`，与内存中 per-launch token 用 `hmac.compare_digest` 比对（`runtime/sidecar/server.py:1323`）。另有 `_reject_origin()` 源校验。

## 2. OpenHands SDK 的实际使用范围

**结论：OpenHands SDK 仅用于 Agent 执行循环，且只有一处真正导入 SDK。**

- 唯一导入点：`runtime/adapters/openhands/adapter.py:127` `from openhands.sdk import LLM, Agent`。
- 辅助模块（不直接导入 SDK 运行逻辑）：
  - `runtime/adapters/openhands/bootstrap.py`：导入前重定向环境（`OH_PERSISTENCE_DIR`、`TEMP`、`MPLCONFIGDIR`、`PATH`），规避 Windows 下 `~/.openhands` 不可写。
  - `runtime/adapters/openhands/events.py`：`rf.task.event.v1` 契约与 SDK→RF 事件映射。
- **包装**：`runtime/costguard/guarded_llm.py` 的 `GuardedLLM` 包裹真实 SDK `LLM`，在每次 `generate` 上做预算/审计（`runtime/adapters/openhands/adapter.py:144-147`）。
- **消费方**：`runtime/harness/agent_runner.py` 的 `AgentRunner` 通过 `OpenHandsRuntimeAdapter` 驱动真实 turn（启动、看门狗超时、取消、产物校验、事件落 SQLite）。
- **依赖**：`openhands-sdk`、`openhands-tools`（`third_party/licences/`，许可证已归档）。

**边界**：论文撰写与 Orchestrator **不经过** OpenHands SDK，直接走 LiteLLM（见 §3）。

> `openhands-sdk` 内部是否经由 LiteLLM 发请求，属 SDK 内部实现，**本审计未验证（NOT VERIFIED）**；但 ResearchForge 自身对 SDK 的封装边界清晰、仅 `adapter.py` 一处。

## 3. LiteLLM 的实际使用范围

**结论：LiteLLM 是**直连模型调用**的底层，被两条业务路径使用，**不**经过 Agent 循环。**

| 路径 | 位置 | 调用方式 |
| --- | --- | --- |
| 论文撰写 | `runtime/thesis/writing.py:105-109` `_litellm_complete` | `litellm.completion(model=litellm_model(config), ...)` |
| Orchestrator | `runtime/harness/orchestrator.py:120-124` `_litellm_complete` | 同上 |
| 供应商解析 | `runtime/llm_provider.py` | `resolve_provider()` + `litellm_model()`（生成 `openai/<model>` 前缀） |

- **可注入**：`WritingService` 与 `Orchestrator` 均以 `complete` 参数注入完成回调，测试可 stub（`self._complete = complete or self._litellm_complete`）。
- **模型前缀**：`litellm_model()` 对不含 `/` 的模型名补 `openai/` 前缀，避免 LiteLLM 歧义。
- **供应商**：默认 DeepSeek（`RF_LLM_PROVIDER` 可覆盖，env 优先，回退 `~/.dsh/.credentials.yaml`）。

**风险点（V2.0 需解决）**：两条路径**各自直接调用 LiteLLM**，无统一模型网关；`runtime/llm_provider.py` 是**单一供应商薄适配层**，无多 provider 路由、无模型能力描述、无统一健康状态。

## 4. 现有 Agent Loop

- **执行入口**：`runtime/harness/agent_runner.py` `AgentRunner.start()` → 创建 task/run 行 → 构建 `AdapterConfig` → `adapter.build()` → 后台线程 `_run()` 驱动 `adapter.run_prompt(prompt)`。
- **监督**：`runtime/supervisor/supervisor.py` + `state.py` 状态机是权威；`runtime/harness/runner.py` `HarnessRunner` 驱动**非模型**命令执行（审批→执行→产物扫描→状态转移）。
- **保护**：看门狗硬超时（杀进程树）、取消（优雅→强杀）、产物校验（`expected_output_files`）、写入范围快照（`workspace_policy`）、命令策略（`policy.py`）。
- **事件**：每次状态转移写 `rf.task.event.v1` 事件（task_id/run_id/seq/type/payload/source）。

**评估**：Agent 循环**真实、完整、非 mock**，但**与 DSH `core/agent-loop` 属同一抽象层**。V2.0 需以 `AgentRuntime` 抽象将其隔离，为切换到 DSH 做准备，**过渡期保留**。

## 5. 现有模型适配和路由

- **适配**：`runtime/llm_provider.py` —— 环境变量 + 回退凭据文件，输出 `ProviderConfig`（name/base_url/model/key_env/api_key/key_source），`describe()` 仅脱敏元数据。
- **路由**：`runtime/harness/agent_config.py` —— 保存的 profile（model/prompt/approvalMode/maxIterations），请求可覆盖（`AgentRunner.resolved()`）。**每 Agent 一个 model 偏好**，无多供应商路由。
- **成本/预算**：`runtime/costguard/` —— `guarded_llm.py`（请求级守卫）、`budget.py`（`CostGuard`，日/任务预算与 token 上限）、`pricing.py`（定价）、`audit.py`。
- **定价**：`runtime/harness/pricing.py`、`runtime/billing/pricing.py`、DB `model_pricing` 表。

**评估**：模型**适配**是薄层，**路由**能力弱（单供应商 + 每 Agent 偏好）。**预算/成本**能力成熟，V2.0 应**保留并纳入统一模型策略**。

## 6. 现有任务管理

- **状态机**：`runtime/supervisor/state.py` `TaskState`：`pending / running / waiting_approval / paused / cancelled / failed_cancellation / completed / failed`，带合法转移矩阵（`ALLOWED`）。
- **持久化表**（`runtime/sidecar/store.py`）：`projects`、`tasks`、`runs`、`events`、`artifacts`、`approvals`、`dag_runs`、`dag_nodes`、`workflow_runs`、`workflow_steps`、`workflow_approvals`、`run_history`、`audit`。
- **DAG 调度**：`runtime/harness/dag_scheduler.py` —— 真实 DAG，节点=一次真实 AgentRunner 调用，依赖并发、重试、失败传播、产物校验。
- **审批**：`approvals` 表 + `runtime/harness/runner.py` 的 approve/deny。

**评估**：已有**任务状态机、DAG、审批、产物**的成熟实现，与 V2.0 的 **Durable Task Engine** 目标高度对应。V2.0 需抽象出统一 `Task` 模型（含 parent/checkpoint/result/approval_status 等 V2.0 要求字段），**优先复用并补强**，而非重建。

## 7. 现有会话管理

- **会话表**：`conversations`、`conversation_messages`。
- **实现**：`runtime/harness/conversation.py`；sidecar 提供对话/Agent 统一入口 `_conversation_or_agent()`。
- **事件**：`events` 表承载 `rf.task.event.v1`，会话事件与任务事件同源。
- **云端**：`runtime/cloud/` 多租户、同步、设备、密钥。

**评估**：会话以**任务/运行/事件**为中心，持久化成熟。DSH 侧有独立 Runtime 会话（V2.0 数据所有权：DSH 管 Runtime 会话，RF 管科研任务）。**RF 不应让 Python 直接管理 DSH 内部会话**，仅存必要 Runtime ID/Session ID/事件映射。

## 8. 现有工具、Skills 和 MCP

- **工具/命令策略**：`runtime/harness/policy.py`（`DEFAULT_ALLOWED_PROGRAMS`、`check_command`）、`workspace_policy.py`（写入范围）、`executor.py`（进程执行）。
- **Skills**：`runtime/extensions/skills.py`（自研 SKILL.md 解析器，不依赖 YAML，惰性加载，安全边界受控）、`registry.py`（三态状态机 + 脚本审批）；内置 `runtime/skills/builtin/literature-review/`。
- **MCP**：`runtime/mcp/` —— 自研 JSON-RPC stdio 客户端（`protocol.py`），`manager.py`（schema 哈希授权、漂移检测、SSRF 防护），`http_transport.py`（HTTP + OAuth，secret 存名经 DPAPI）。内置服务器 `files_report.py`、`loopback_http.py`。
- **插件三态模型**：`runtime/extensions/model.py` —— skill/mcp/plugin，四轴（installed/enabled/authorized/executed），插件 digest allow-list。
- **市场**：`runtime/market/`。

**评估**：工具/Skills/MCP **安全模型成熟**，但与 DSH 的 `core/tools`、`skill/*`、`mcp/*` 属**同一抽象层，构成重复**。V2.0 应经 `AgentRuntime` 抽象隔离，安全策略迁移为 DSH 沙箱/审批配置。

## 9. 现有科研领域服务

**核心领域能力（保留并强化，禁止无理由重写）**：

| 能力 | 实现 | 证据 |
| --- | --- | --- |
| 文献检索 | Crossref/OpenAlex/arXiv，带溯源/限速/验证 | `runtime/thesis/literature.py` |
| 文献核验 | DOI/标题/记录核验 | `runtime/thesis/literature_verify.py` |
| 证据图谱 | Claim/Source/Evidence/Citation/Locator/Verification | `runtime/thesis/evidence_graph.py`、`evidence.py` |
| ClaimVerifier | 双引擎，四类裁决，append-only | `runtime/thesis/claim_verifier.py` |
| **质量评估** | **10 维度确定性规则，证据绑定，无模型调用** | `runtime/thesis/quality_evaluator.py` |
| 多角色评审 | 编排器+4 评审，冲突检测，分级严重度 | `runtime/thesis/review_engine.py`、`review.py` |
| 论文撰写 | 复用共享 provider，禁虚构引用 | `runtime/thesis/writing.py` |
| Word 导出 | 学校模板驱动，python-docx 真实结构 | `runtime/thesis/docx.py` |
| PDF 解析 | PDF 提取与证据抽取 | `runtime/thesis/pdf.py`、`pdf_extractor.py` |
| 实验分析 | 确定性分析模板（group_stats/welch/correlation） | `runtime/research/skills.py` |
| 数字核验 | 报告数值 vs 实测指标，引用可解析 | `runtime/research/verifier.py` |
| 工作流 | LangGraph 分阶段 + checkpoint | `runtime/research/workflow.py`、`runner.py` |
| 实验溯源 | 内容寻址 manifest | `runtime/research/manifest.py` |

**重要发现（超出既有审计报告）**：`runtime/thesis/quality_evaluator.py`（RC6.6）已实现**确定性、证据绑定的 10 维度论文质量评估**，明确**不引入模型调用**，无法从图谱判定的维度（新颖性、局限性披露）标注 `REQUIRES_ASSESSMENT` 交人工确认，聚合分数仅覆盖可计算维度。**这是 V2.0 第七阶段"Research Quality System"的现成基础，应直接复用。**

## 10. 当前测试覆盖率和运行方式

- **测试数量**：87 个 `test_*.py`（`tests/`）。
- **运行配置**：`pytest.ini` —— `testpaths=tests`，`addopts=-p no:cacheprovider -p no:tmpdir`，标记 `realnetwork`（外部 registry 实时调用，不可达时 `BLOCKED` 跳过）。
- **测试分层**：`tests/unit/`、`tests/integration/`、`tests/runtime-integration/`、`tests/cloud/`、`tests/security/`、`tests/contracts/`、`tests/support/`。
- **覆盖主题**：claim_verifier、evidence_graph、thesis（writing/docx/core）、review_engine、pdf_extractor、skill_parser、provider、policy、sandbox、mcp_grants、outbound_ssrf、injection、multi_agent_review、literature_verification、dag 可靠性、research_e2e 等。
- **覆盖率百分比**：**NOT VERIFIED**（`pytest.ini` 无 `--cov` 配置，未运行 coverage 统计）。

**评估**：测试体系**分层清晰、覆盖面广**，含安全与契约测试。V2.0 每个新增接口/改造必须有对应测试，沿用现有 pytest 体系即可。

## 11. 与 V2.0 目标的基线差距

| V2.0 目标 | 现状 | 差距 |
| --- | --- | --- |
| L2 Agent Runtime 可替换 | OpenHands SDK 硬耦合（仅 `adapter.py`） | 需抽象 `AgentRuntime`，当前**无统一抽象** |
| Runtime Adapter | 无 | **需新建**（`AgentRuntime`/`DSHAdapter`/契约） |
| Durable Task Engine | 任务状态机 + DAG + 工作流已存在 | **需统一 Task 模型**（parent/checkpoint/result 等字段），补强恢复/幂等 |
| Research Orchestrator | Orchestrator + DAG + 工作流已存在 | **需强化**为 Research Coordinator + 质量门禁 |
| 统一模型网关 | 两条直连 LiteLLM 路径，单供应商 | **需统一**模型策略/能力描述/路由，避免双网关 |
| Research Quality System | quality_evaluator 已存在（确定性） | **需扩展**为五层体系，明确确定性 vs 模型评价 |
| Observability | llm_call_log + costguard + audit 已存在 | **需整合**为三层追踪 + 成本/成功率指标 |
| 数据所有权 | RF 库表丰富 | **需明确** RF vs DSH 数据边界，避免 DSH 直写生产库 |
| 安全 | sidecar token + 沙箱 + MCP 授权已存在 | **需保证**集成不降低 DSH 安全策略 |

## 12. 基线复核结论

1. **代码状态与既有审计报告基本一致**，并**新增发现** `runtime/thesis/quality_evaluator.py`（质量评估已存在，是 V2.0 质量体系的现成基础）。
2. **两条模型路径**（直接 LiteLLM + OpenHands SDK LLM）是 V2.0 **统一模型网关**的直接动因。
3. **OpenHands SDK 耦合边界清晰**（仅 `adapter.py`），为 `AgentRuntime` 抽象提供了干净的切分点。
4. **任务/工作流/证据/质量/成本**已有成熟资产，V2.0 以**复用 + 抽象 + 补强**为主，**避免推倒重写**。
5. 未验证项：测试覆盖率百分比、OpenHands SDK 内部 LiteLLM 路由、DSH 实际集成可行性，均标注 `NOT VERIFIED`，需在 P1 探针阶段验证。

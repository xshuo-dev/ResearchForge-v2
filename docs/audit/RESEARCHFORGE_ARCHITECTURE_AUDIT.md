# ResearchForge 架构审计

> 审计范围：`E:\ResearchForge` 全量源码（非仅 README）。审计方式：只读源码走查 + 依赖清单核对 + 现有文档交叉验证。
> 审计日期：2026-11-26。状态：**已验证（VERIFIED）**，未实际运行的部分单独标注 `NOT VERIFIED`。

## 0. 结论摘要

- ResearchForge 是一套**已完成工程化**的论文科研桌面/云端产品，核心是 **Python 3.12 运行时 + Tauri(Rust) 桌面壳 + React(TS) UI**，Agent 循环建立在 **OpenHands SDK** 之上，模型调用通过 **LiteLLM**。
- 项目已实现一整套**通用 Harness 基础设施**：Agent 循环、模型供应商适配、工具/审批、MCP 客户端、Skills 解析、插件三态模型、会话事件日志、DAG 多智能体调度、LangGraph 工作流引擎、任务监督状态机、资源预算与审计。
- 项目同时实现了**完整的科研领域能力**：文献检索（Crossref/OpenAlex/arXiv）、证据图谱、论点核验（ClaimVerifier）、论文撰写、Word 导出、多角色交叉评审。
- **关键判断**：通用 Harness 层（runtime/harness、runtime/mcp、runtime/extensions、runtime/research/workflow）与 DSH 开源生态高度重叠，属于"重复开发通用基础设施"；科研领域层（runtime/thesis、runtime/research 的验证/证据部分）是 ResearchForge 的核心价值，应保留。
- 本审计**未修改任何业务代码**，仅做只读分析。

## 1. 整体架构与技术栈

| 层 | 实现 | 证据 |
| --- | --- | --- |
| 桌面壳 | Tauri(Rust)：`apps/desktop/src-tauri/`，含 sidecar/workspace/store/runtime 模块 | `apps/desktop/src-tauri/src/*.rs` |
| Web UI | React + Vite + TS，共享组件库 | `apps/web/src/`、`packages/workbench-ui/src/` |
| 前端契约 | TS/Python 双端契约包 | `packages/contracts/ts/`、`packages/contracts/python/rf_contracts/` |
| 运行时 | Python 3.12，本地 sidecar HTTP 服务承载一切能力 | `runtime/sidecar/server.py`（80KB，核心路由） |
| 云端控制面 | FastAPI（`apps/api/main.py`）+ PostgreSQL 迁移 | `apps/api/main.py`、`runtime/cloud/`、`deploy/postgres/` |
| Agent 循环 | OpenHands SDK（`openhands-sdk`/`openhands-tools`） | `runtime/adapters/openhands/adapter.py` |
| 模型调用 | LiteLLM + 环境变量 provider | `runtime/llm_provider.py`、`requirements.lock.txt` |
| 工作流 | LangGraph（`langgraph`）+ SqliteSaver checkpoint | `runtime/research/workflow.py` |
| 第三方依赖 | 194 个发行版（桌面闭包） | `runtime/requirements-desktop.txt` |

**架构分层**：`ResearchForge = Harness 基础设施层 + 科研领域层 + 产品层（UI/云）`。Harness 层与科研层在 `runtime/` 下直接耦合，边界并非显式接口隔离。

## 2. Agent Runtime 与执行循环

**实现**：`runtime/harness/agent_runner.py` 中的 `AgentRunner` 是执行入口，`_LiveAgent` 管理一次 turn 的线程、取消、看门狗与子进程树清理。真正的模型循环在 `runtime/adapters/openhands/`：

- `adapter.py`（20KB）：唯一导入 `openhands.sdk` 的模块，封装 Agent 构建、`run_prompt`、`interrupt`、`hard_stop`、`close`。
- `bootstrap.py`：在导入 OpenHands SDK 前重定向 `OH_PERSISTENCE_DIR`、`TEMP`、`MPLCONFIGDIR`、`PATH`，规避 Windows 下 `~/.openhands` 与临时目录不可写问题。
- `events.py`（16KB）：`rf.task.event.v1` 事件契约 + OpenHands→ResearchForge 事件映射。

**监督循环**（`runtime/supervisor/supervisor.py`、`state.py`）：任务状态机（pending/running/waiting_approval/…）是权威，每次转移写入事件日志。`runtime/harness/runner.py` 的 `HarnessRunner` 驱动**非模型**的命令执行（审批→执行→产物扫描→状态转移），用于验证实时事件管线。

**执行保护**：`executor.py`（进程树 kill、`pid_alive`）、`workspace_policy.py`（写入范围快照与校验）、`policy.py`（命令策略、`DEFAULT_ALLOWED_PROGRAMS`）。

**评估**：Agent 循环完整、真实（非 mock），含看门狗超时、取消、产物校验。这是可复用的成熟实现，但**与 DSH 的 agent-loop 属于同一抽象层，构成重复**。

## 3. 模型供应商适配层

`runtime/llm_provider.py` 是**唯一**的模型供应商解析点：

- `resolve_provider()`：环境变量优先（`RF_LLM_PROVIDER`/`RF_LLM_BASE_URL`/`RF_LLM_MODEL`/`RF_LLM_KEY_ENV`），默认 DeepSeek（`https://api.deepseek.com`，`deepseek-flash`），回退读取 `~/.dsh/.credentials.yaml`。
- `litellm_model()`：LiteLLM 需要 provider 前缀，生成 `openai/<model>`。
- `ProviderConfig.describe()`：仅输出脱敏元数据，密钥不落盘、不入日志。

`runtime/costguard/`（`guarded_llm.py`、`budget.py`、`pricing.py`、`audit.py`）在模型调用外层做预算/审计保护。

**评估**：供应商适配是**薄适配层**（env + LiteLLM），能力单一（默认一个供应商），远弱于 DSH 的多 provider 适配器（`dsh-llm-pi-ai` 多路由 + OAuth）。属于可被 DSH 直接取代的部分。

## 4. API 调度与模型路由

- 模型路由：`AgentRunner` 从 `agent_config.load_profile()` 读取保存的 profile（model/prompt/approvalMode/maxIterations），请求可覆盖（`resolved()`）。
- 调度：sidecar 是同步请求/线程模型（`runtime/sidecar/server.py` 的 `do_GET/do_POST/do_DELETE/do_PUT` + `handle()` 路由分发）；研究命令并发上限 `MAX_CONCURRENT=2`（`runtime/research/runner.py`）。
- 云端：FastAPI 控制面（`runtime/cloud/app.py`）提供多租户、计费、同步、网关。

**评估**：路由是"单一 env 供应商 + 每 agent 一个 model 偏好"，没有 DSH 那种**按请求选择 provider、持久化路由、多供应商并存**的能力。

## 5. Plugin / Skills 注册与加载机制

`runtime/extensions/` 定义了**三态扩展模型**（`model.py`）：

- 三种 kind：`skill` / `mcp` / `plugin`。
- 四条独立事实轴：**installed / enabled / authorized / executed**，任何一条都不能替代另一条。
- 插件（可执行代码）默认禁用，仅在二进制 SHA-256 命中显式 allow-list 时才加载。
- MCP 工具授权绑定**工具 schema 哈希**，schema 变化即撤销授权。

**Skills**（`runtime/extensions/skills.py`、`registry.py`）：

- 自研极简 SKILL.md 前端解析器（**不依赖 YAML 库**），拒绝锚点/别名/嵌套/危险 token，边界受控（`HEAD_BYTES`、`MAX_BODY_BYTES`、`MAX_FILES`、`MAX_DEPTH`）。
- 惰性加载指令体，`SkillIndex.scan()` 只读头部。
- 内置技能 `runtime/skills/builtin/literature-review/`（含 `SKILL.md`、`references/method.md`、`scripts/collect_sources.py`）。
- 脚本执行需**单独审批**，且拒绝在技能包自身目录内运行。

**Marketplace**：`runtime/market/`（catalog/registry/publishers/reviews/abuse），`scripts/build_market_catalog.py`。

**评估**：三态模型与 DSH 的 Skill/MCP/Plugin 语义一致，安全模型（schema 哈希授权、插件 digest allow-list）设计成熟。属于**与 DSH 高度重叠、可复用其设计的通用基础设施**。

## 6. MCP 接入机制

`runtime/mcp/` 是**自研 MCP 客户端**（`protocol.py` 12KB）：

- 自实现 JSON-RPC 2.0 stdio 传输，协议版本 `2025-06-18`，NDJSON 消息，不经过 shell（argv 列表）。
- 硬超时、stderr 日志脱敏、停止无残留子进程（Windows `CREATE_NO_WINDOW` + psutil）。
- `manager.py`：ServerSpec、生命周期、**工具授权绑定 schema 哈希**、`drift()` 漂移检测、`check_outbound_url()` SSRF 防护（拒绝回环/私有网段/云元数据）。
- `http_transport.py`：HTTP transport + OAuth（secret 仅存名称，经 DPAPI）。
- 内置服务器：`servers/files_report.py`、`servers/loopback_http.py`。

**评估**：功能完整且安全，但**是 DSH `dsh-mcp-client`/`dsh-mcp-manager` 的重复实现**。DSH 提供 stdio + Streamable HTTP、凭据轮换、远程管理，能力更全。

## 7. 多 Agent 协作机制

- `runtime/harness/agent_registry.py`（18KB）：10 个专业学术 Agent 定义（research-planner、literature-agent、research-gap-agent、methodology-agent、outline-agent、writing-agent、citation-agent、reviewer-agent、data-agent、formatting-agent），每个含系统指令、工具白名单、模型偏好、输入/输出 schema、执行/重试策略。
- `runtime/harness/orchestrator.py`：自然语言 → 结构化任务计划（projectTitle/direction/tasks[agent,outputs,dependsOn]），确认后建项目。
- `runtime/harness/dag_scheduler.py`（40KB）：**真实 DAG 调度器**，每个节点是一次真实 `AgentRunner.start()` 调用，节点按依赖并发、失败按重试策略、下游传播取消；`Research Director` 把目标转成 DAG 并聚合结果。

**评估**：DAG 多智能体是自研实现，功能真实完整。DSH 通过 `subagent`/`agent-team` 提供等价能力（fork/spawn 子智能体、共享任务板、消息邮箱），属同一抽象层，构成**可评估整合的重复**。

## 8. 工作流引擎

`runtime/research/workflow.py`（16KB）：基于 **LangGraph** 的分阶段科研工作流，节点 `plan → retrieve → experiment → verify → review(human) → write`，`SqliteSaver` checkpoint 持久化，支持中断/恢复（`interrupt`/`Command(resume=)`），本科/研究生两套阶段序列。

`runtime/research/runner.py`：`ResearchRunner` 驱动工作流与外部研究命令（子进程、超时、取消、按 run 隔离 checkpoint 库）。

**评估**：LangGraph 工作流是**自研领域工作流**（科研阶段语义），而非通用流程引擎。DSH 提供 `workflow`/`tool-workflow`（前台扇出）与 `dsh_workflow` 插件（持久化、可恢复、带权限的能力 VM）。**领域语义应保留，通用编排可参考/整合 DSH**。

## 9. 会话管理与持久化

- 事件日志：`rf.task.event.v1`，每条含 task_id/run_id/seq/type/payload/source，落 SQLite（`runtime/sidecar/store.py` 90KB）。
- 会话状态：`runtime/harness/conversation.py`、`runtime/supervisor/state.py`。
- 工作区/项目：`runtime/harness/projectfs.py`、`workspace_policy.py`。
- 云端：多租户、同步、计费、迁移（`runtime/cloud/` + PostgreSQL）。

**评估**：会话以"任务/运行/事件"为中心，持久化成熟。DSH 以**不可变会话事件日志（JSONL vN）+ 投影**为核心，模型可见即已记录。属同一抽象，DSH 设计更通用。

## 10. 项目管理与前端 UI

- 桌面：Tauri 壳，`apps/desktop/src/{api,client,main}.tsx`，`src-tauri/src/{runtime,sidecar,store,workspace}.rs`。
- 组件库：`packages/workbench-ui/src/components/`（Conversation、RunView、Timeline、ToolCalls、ResearchPanel、ThesisPanel、Evidence、Literature、Market、Mcp、Models、Skills、Workflows、Writing 等 19 个页面 + 设计系统）。
- 云控制台：`packages/workbench-ui/src/cloud/CloudConsole.tsx`、`apps/web/src/`。

**评估**：UI 是**领域产品界面**（科研工作台），是 ResearchForge 的产品价值所在，应保留；但底层 RPC/流式管线可替换为 DSH 的会话事件流。

## 11. 文献检索与知识库

`runtime/thesis/literature.py`（22KB）：

- 三家供应商：Crossref、OpenAlex、arXiv，真实网络调用。
- 每条记录带**来源溯源**（provider、query、时间、耗时）。
- 进程内**限速**（每 provider 间隔），遵守 `Retry-After`。
- 验证保守：DOI 需 Crossref 确认 + 标题模糊匹配才算 verified；区分 `RecordNotFound` 与 `SourceUnavailable`。
- `literature_verify.py`：文献核验 + 记录核验结果。
- `evidence.py` / `evidence_graph.py`（47KB）：证据账本与图谱。

**评估**：这是**领域能力，DSH 生态无等价的完整实现**（`deepseek-aix` 的文献 MCP 是最近似的，见生态报告）。应**保留自研**，可参考其多源聚合设计。

## 12. 论文生成与 Word 导出

- `runtime/thesis/writing.py`：论文撰写，复用共享 provider（`resolve_provider`+LiteLLM），系统提示明确"绝不虚构引用"，缺失密钥即报错、不回退模板。
- `runtime/thesis/model.py`：学位/论文 profile。
- `runtime/thesis/docx.py`（15KB）：**学校模板驱动的 Word 导出**，用 `python-docx` 生成真实 Word 结构（标题级别、样式、页面设置），模板解析页边距/字体/样式名；python-docx 缺失时回退 Markdown/HTML 并如实声明。
- `runtime/thesis/pdf.py` / `pdf_extractor.py`（18KB）：PDF 解析与证据抽取。
- `runtime/thesis/bibliography.py`、`numbering.py`、`review.py`。

**评估**：论文生成 + 学校模板 Word 导出是**领域核心价值**，必须保留。DSH 的 `office-kit` 是**渲染/转换**（Office→PDF/PNG、重算），**不生成符合学校模板的结构化 docx**，不能直接替代。

## 13. ClaimVerifier / 学术论点核验

`runtime/thesis/claim_verifier.py`（25KB，RC6.4）：

- **双引擎**：确定性规则分析器（离线、绝不臆断裁决）+ 可选模型分析器（严格 JSON schema、失败回退 `INSUFFICIENT`，绝不编造裁决）。
- 四类裁决不可合并：`SUPPORTS / PARTIALLY_SUPPORTS / CONTRADICTS / INSUFFICIENT`。
- 裁决以**append-only 历史**持久化到证据图谱（`claim_verifications`），后续冲突裁决共存。

**评估**：这是 ResearchForge **最核心的领域能力与差异化价值**，DSH 生态无等价实现（`dsh-scholar` 的 Claim/Evidence 是设计参照，见生态报告）。**必须保留自研**。

## 14. 论文质量评价与引用真实性验证

- `runtime/research/verifier.py`（7KB）：数字核验——从报告抽取数值断言，与实验实测指标比对，输出 verified/mismatch/unverified；`citations_are_resolvable()` 校验 `[n]` 引用是否指向存在的记录。
- `runtime/thesis/review_engine.py`（25KB，RC6.5）：**多角色学术交叉评审**——编排器 + 文献/证据/方法/数据四评审，并行执行、检测冲突、分级严重度，每条 finding 绑定真实 `claim_id/evidence_id/source_id` 并附引用原文，评审从不靠简单多数投票。
- `runtime/research/skills.py`：确定性分析模板（group_statistics、welch_test、correlation），供核验比对实测指标。
- `runtime/research/manifest.py`：实验溯源（输入/种子/依赖锁/日志哈希），内容寻址。

**评估**：质量评价与引用真实性验证是**领域能力，保留自研**。

## 15. 功能域清单（供映射使用）

| # | 功能域 | 主要源码位置 | 性质 |
| --- | --- | --- | --- |
| 1 | Agent Runtime / 执行循环 | `runtime/harness/agent_runner.py`、`runtime/adapters/openhands/` | 通用基础设施 |
| 2 | 模型供应商适配 | `runtime/llm_provider.py`、`runtime/costguard/` | 通用基础设施 |
| 3 | API 调度 / 模型路由 | `runtime/sidecar/server.py`、`runtime/harness/agent_config.py` | 通用基础设施 |
| 4 | Plugin / Skills 注册加载 | `runtime/extensions/` | 通用基础设施 |
| 5 | MCP 接入 | `runtime/mcp/` | 通用基础设施 |
| 6 | 多 Agent 协作 | `runtime/harness/dag_scheduler.py`、`agent_registry.py`、`orchestrator.py` | 通用基础设施 |
| 7 | 工作流引擎 | `runtime/research/workflow.py` | 领域 + 通用编排 |
| 8 | 会话管理 / 持久化 | `runtime/sidecar/store.py`、`runtime/supervisor/`、`runtime/cloud/` | 通用基础设施 |
| 9 | 项目管理 / UI | `packages/workbench-ui/`、`apps/desktop/` | 产品层 |
| 10 | 文献检索 / 知识库 | `runtime/thesis/literature.py`、`evidence*.py` | 领域能力 |
| 11 | 论文生成 | `runtime/thesis/writing.py` | 领域能力 |
| 12 | Word 导出 | `runtime/thesis/docx.py` | 领域能力 |
| 13 | ClaimVerifier | `runtime/thesis/claim_verifier.py` | 领域能力（核心） |
| 14 | 质量评价 / 引用验证 | `runtime/research/verifier.py`、`runtime/thesis/review_engine.py` | 领域能力 |

## 16. 与 DSH 的重复度初判

**通用 Harness 基础设施（与 DSH 高度重复，建议复用/整合）**：

1. Agent Runtime 与执行循环（DSH `core/agent-loop`）。
2. 模型供应商适配与路由（DSH `llm/*`，含多 provider）。
3. MCP 客户端与管理（DSH `mcp/*`）。
4. Skills 解析与注册（DSH `skill/*`）。
5. 插件三态模型与市场（DSH plugin-manager/plugin-market）。
6. 会话事件日志与持久化（DSH `core/session`）。
7. 多智能体（子智能体/团队）（DSH `subagent/*`、`team/agent-team`）。
8. 调度与循环任务（DSH `schedule/*`、`dsh-loop`）。
9. 沙箱与审批策略（DSH `sandbox/*`、`guard/*`）。

**科研领域层（DSH 生态无等价，建议保留自研）**：

1. ClaimVerifier 论点核验（`runtime/thesis/claim_verifier.py`）。
2. 证据图谱与证据账本（`runtime/thesis/evidence*.py`）。
3. 文献检索与核验（`runtime/thesis/literature.py`）。
4. 论文生成（`runtime/thesis/writing.py`）。
5. 学校模板 Word 导出（`runtime/thesis/docx.py`）。
6. 数字/引用核验与多角色评审（`runtime/research/verifier.py`、`runtime/thesis/review_engine.py`）。

> 详细重复度量化、逐项目分类见 `DSH_ECOSYSTEM_RESEARCH.md`、`PLUGIN_COMPATIBILITY_MATRIX.md`、`ARCHITECTURE_MAPPING.md`。

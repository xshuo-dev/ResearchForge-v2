# 架构功能映射

> 对照 ResearchForge 现状（已审计）与 DSH 现有能力（已验证源码），给出每个模块的处理方式。
> 处理口径：**REUSE** 直接复用 / **ADAPT** 适配后复用 / **KEEP** 保留自研 / **REPLACE** 未来替换 / **DEPRECATE** 计划淘汰 / **INVESTIGATE** 证据不足继续调查。
> 所有 DSH 能力均经源码验证；未实际验证的标注 `NOT VERIFIED`。审计日期：2026-11-26。

## 1. 功能映射对照表

| 功能 | ResearchForge 现状 | DSH 现有能力 | 建议 | 处理方式 |
| --- | --- | --- | --- | --- |
| Agent Runtime / 执行循环 | OpenHands SDK 循环 + 自研看门狗/取消/产物校验（`runtime/harness/agent_runner.py`、`runtime/adapters/openhands/`） | `core/agent-loop`（turn/step/工具执行/持久会话），能力完备 | 复用或保留 | **REPLACE**（远期以 DSH agent-loop 为底层；过渡期保留自研避免中断论文链路） |
| 模型适配 | 薄适配层（env + LiteLLM，默认单一供应商，`runtime/llm_provider.py`） | `llm-deepseek` + `llm-pi-ai`（多 provider 路由、OAuth、重试、令牌计量） | 优先复用 | **REPLACE**（多模型供应商直接采用 DSH LLM seam） |
| 模型路由 | 单一 env 供应商 + 每 agent 一个 model 偏好（`agent_config.py`） | 按请求选择 provider，持久化路由，多供应商并存 | 评估整合 | **ADAPT**（保留每 Agent 模型偏好，接入 DSH 多路由） |
| Plugin 系统 | 三态模型（skill/mcp/plugin）+ digest allow-list（`runtime/extensions/model.py`） | plugin-manager + plugin-market，bundle/patch 组合 | 优先复用 | **REPLACE**（采用 DSH 插件体系与市场） |
| Skills | 自研 SKILL.md 解析器 + 惰性加载 + 内置 literature-review（`runtime/extensions/skills.py`） | `skill`/`skill-filesystem`/`tool-skill`，多源合并 | 优先复用 | **ADAPT**（复用 DSH skill 注册表，迁移内置技能内容） |
| MCP | 自研 JSON-RPC stdio 客户端 + schema 哈希授权 + SSRF 防护（`runtime/mcp/`） | `mcp-client`/`mcp-manager`，stdio+HTTP、凭据轮换、远程管理 | 优先复用 | **REPLACE**（采用 DSH MCP 管理；RF 的安全策略作为配置迁移） |
| 多 Agent | 自研 DAG 调度 + 10 个学术 Agent + Research Director（`dag_scheduler.py`、`agent_registry.py`、`orchestrator.py`） | `subagent/*`（fork/spawn）、`team/agent-team`（任务板/邮箱） | 评估整合 | **ADAPT**（领域 Agent 角色保留，协调层接 DSH 多智能体） |
| 工作流 | LangGraph 分阶段科研工作流（plan/retrieve/experiment/verify/review/write，`research/workflow.py`） | `workflow`/`tool-workflow` + `dsh_workflow` 插件（持久、可恢复、治理） | 评估整合 | **KEEP**（领域阶段语义保留）+ **ADAPT**（通用编排接 DSH 工作流层） |
| 文献检索 | Crossref/OpenAlex/arXiv + 溯源 + 限速 + 验证（`thesis/literature.py`） | `deepseek-aix` 多源文献 MCP（PubMed/Europe PMC/bioRxiv/Crossref/OpenAlex/S2/arXiv） | 复用或扩展 | **KEEP**（RF 文献核验体系保留）+ **ADAPT**（可扩展 DSH 多源聚合） |
| 论文知识库 | 证据账本 + 证据图谱（`thesis/evidence.py`、`evidence_graph.py`） | `dsh-scholar` Claim/Evidence + knowledge-registry | 保留领域能力 | **KEEP**（RF 证据图谱保留，参考 dsh-scholar 设计） |
| ClaimVerifier | 双引擎论点核验，四类裁决，append-only（`thesis/claim_verifier.py`） | 无等价实现（dsh-scholar Claim 模式为参照） | 优先保留自研 | **KEEP**（核心差异化，绝不替换） |
| 论文生成 | 论文撰写，复用共享 provider，禁虚构引用（`thesis/writing.py`） | 无等价领域实现 | 保留领域能力 | **KEEP** |
| Word 导出 | 学校模板驱动，python-docx 真实结构（`thesis/docx.py`） | `office-kit` 仅渲染/转换（Office→PDF/PNG），不生成模板化 docx | 评估复用 | **KEEP**（RF 模板导出保留；DSH office-kit 可辅助预览/转换） |
| 会话管理/持久化 | 任务/运行/事件日志（SQLite，`sidecar/store.py`、`supervisor/`） | `core/session` 不可变事件日志（JSONL vN）+ 投影 | 评估整合 | **ADAPT**（领域状态保留，事件流接 DSH 会话日志） |
| 调度/循环任务 | 无专门循环任务 | `schedule/*` + `dsh-loop`（`/loop`、多并发循环） | 评估整合 | **ADAPT**（引入 dsh-loop 支持长周期科研任务） |
| 沙箱/审批策略 | 命令策略 + 写入范围 + 审批（`harness/policy.py`、`workspace_policy.py`） | `sandbox/*`（local/policy/windows-acl）+ `guard/*` | 评估整合 | **ADAPT**（迁移安全策略至 DSH 沙箱/审批） |
| 项目管理/UI | 19 个科研工作台页面 + Tauri 壳（`workbench-ui`、`apps/desktop`） | DSH Web/Desktop + 可插拔 UI | 评估整合 | **KEEP**（领域产品 UI 保留）+ **ADAPT**（底层会话/RPC 接 DSH） |
| 质量评价/引用验证 | 数字核验 + 多角色交叉评审（`research/verifier.py`、`thesis/review_engine.py`） | 无等价实现 | 保留领域能力 | **KEEP** |

## 2. 各模块处理方式详述

### 2.1 REPLACE（未来替换，通用基础设施）

以下模块与 DSH 高度重叠，且 DSH 能力更全、维护更活跃，建议在迁移路线中**以 DSH 替换**，替换为进程级/服务级集成：

- **Agent Runtime** → DSH `core/agent-loop`。
- **模型适配** → DSH `llm/*`（多 provider）。
- **Plugin 系统** → DSH plugin-manager/market。
- **MCP 接入** → DSH `mcp/*`。

> 替换的**前提**：DSH 版本锁定（当前 `0.2.3-alpha.2`，developer preview 有不兼容变更）。替换需经 `MIGRATION_ROADMAP.md` 的 P2–P4 阶段灰度验证，**不得一次性切换**。

### 2.2 ADAPT（适配后复用，需对接）

以下模块**复用 DSH 能力**，但需保留 ResearchForge 的领域语义或安全策略并对接：

- **模型路由**：保留每 Agent 模型偏好，接入 DSH 多路由。
- **Skills**：复用 DSH skill 注册表，迁移内置技能内容与脚本审批策略。
- **多 Agent**：领域 Agent 角色保留，协调层接 DSH 多智能体（`dsh-agent-teams`/`subagent`）。
- **工作流**：领域阶段保留，通用编排接 DSH 工作流层（`dsh_workflow`）。
- **文献检索**：RF 核验体系保留，扩展 DSH 多源聚合。
- **会话管理**：领域状态保留，事件流接 DSH 会话日志。
- **调度/循环**：引入 `dsh-loop`。
- **沙箱/审批**：迁移安全策略至 DSH 沙箱/审批。
- **UI**：领域面板保留，底层会话/RPC 接 DSH。

### 2.3 KEEP（保留自研，领域核心，绝不替换）

以下为 ResearchForge **核心价值与差异化能力**，DSH 生态无等价实现，**必须保留自研**：

- **ClaimVerifier**（`runtime/thesis/claim_verifier.py`）——双引擎论点核验，四类裁决，append-only。
- **证据图谱/证据账本**（`runtime/thesis/evidence.py`、`evidence_graph.py`）。
- **论文生成**（`runtime/thesis/writing.py`）。
- **学校模板 Word 导出**（`runtime/thesis/docx.py`）。
- **质量评价/引用验证**（`runtime/research/verifier.py`、`runtime/thesis/review_engine.py`）。
- **科研工作流领域阶段语义**（`runtime/research/workflow.py` 的 plan/retrieve/experiment/verify/review/write）。

### 2.4 DEPRECATE（计划淘汰）

- **无强制淘汰项**。自研的 OpenHands 适配层（`runtime/adapters/openhands/`）在 DSH 接入稳定后可**计划淘汰**，但**过渡期必须保留**，以保证论文生成能力不中断。

### 2.5 INVESTIGATE（证据不足，继续调查）

- **DSH 集成方式的具体技术可行性**（Node sidecar 与 Python 领域层的事件流对接、DSH Python SDK 的能力边界）——需在 P1 阶段做**可行性探针**验证。当前 `NOT VERIFIED`。
- **DSH 版本锁定策略**——developer preview 的不兼容变更对插件（强绑定 `0.2.2-rc.5`）的影响，需在 P1 验证。
- **`dsh-scholar` 与 RF 证据/Claim 体系的语义映射**——两者模型不同，能否抽取复用需进一步设计验证。

## 3. 重复度量化

**ResearchForge 与 DSH 重复的功能（通用 Harness 基础设施）**：Agent Runtime、模型适配、模型路由、Plugin 系统、Skills、MCP、多 Agent、工作流编排、会话持久化、调度、沙箱审批。

**不重复（ResearchForge 独有领域能力）**：ClaimVerifier、证据图谱、文献检索与核验、论文生成、学校模板 Word 导出、数字/引用核验、多角色评审。

**粗略量化**：按模块计，ResearchForge 约 **10 个模块与 DSH 重复**（占功能域的约 60%），**约 7 个模块为领域独有**（占约 40%）。重合部分集中在**通用 Harness 基础设施**，正是"停止重复开发通用基础设施"所针对的范围。

> 重复度量化基于功能域计数，为审计估算，非精确代码行级度量。

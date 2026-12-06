# 目标架构设计

> 目标：**ResearchForge = DSH Harness + Research Domain Layer + Research UI**。
> 原则：**清晰接口边界，避免 ResearchForge 与 DSH 紧耦合**；科研领域层保持独立、可替换、可保留。
> 审计日期：2026-11-26。未验证部分标注 `NOT VERIFIED`。

## 1. 设计目标

停止重复开发通用 Harness 基础设施，将开发重心转向**专业论文科研 Agent**。ResearchForge 从"自研全套运行时 + 领域能力"转变为"**DSH Harness 之上的科研领域产品**"。

## 2. 目标架构总览

```text
┌─────────────────────────────────────────────────────────────┐
│  Research UI（产品层，保留自研）                               │
│  独立科研项目管理界面 · 自然语言建项目 · 多模型选择 ·          │
│  多 Agent 协作 · 论文全流程工作流 · 进度/日志 · 证据/质量报告  │
│  Word/PDF 导出                                              │
└───────────────────────────┬─────────────────────────────────┘
                            │ Research Domain API（稳定接口）
┌───────────────────────────┴─────────────────────────────────┐
│  Research Domain Layer（科研领域层，保留自研，独立可替换）     │
│  Literature Agent · Research Planning Agent ·                 │
│  Academic Writing Agent · Citation Verification Agent ·       │
│  ClaimVerifier · Experiment Analysis Agent ·                  │
│  Academic Review Agent · Document Generation Agent            │
│  证据图谱 / 文献核验 / 论文生成 / 学校模板 Word 导出           │
└───────────────────────────┬─────────────────────────────────┘
                            │ DSH Adapter（唯一耦合点，适配边界）
┌───────────────────────────┴─────────────────────────────────┐
│  DSH Harness（底层基础设施，复用，锁定版本）                   │
│  Agent Runtime · Model Adapter · Tool Registry · Skills ·     │
│  MCP · Session · Sandbox · Scheduler · Workflow · Subagent    │
└─────────────────────────────────────────────────────────────┘
```

**三层职责**：

- **底层基础设施（DSH）**：通用 Agent 能力，全部复用 DSH，ResearchForge **不重写**。
- **科研领域层**：论文科研的专业能力，ResearchForge **保留自研**，通过领域 Agent 暴露能力。
- **产品层（Research UI）**：科研产品界面与工作流，**保留自研**，仅依赖领域层与 DSH 会话事件流。

## 3. 底层基础设施层（DSH Harness，REUSE）

全部由 DSH 提供，ResearchForge 以**锁定版本**集成（进程级/服务级），不复制其代码：

| 能力 | DSH 提供 | ResearchForge 处理 |
| --- | --- | --- |
| Agent Runtime | `core/agent-loop` | 复用，不自研循环 |
| Model Adapter | `llm-deepseek`、`llm-pi-ai` | 复用，多模型供应商 |
| Model routing | LLM seam 多路由 | 适配：保留每 Agent 偏好 |
| Tool Registry | `core/tools` + 工具包 | 复用，领域工具经此注册 |
| Skills | `skill/*`、`tool-skill` | 适配：迁移内置技能 |
| MCP | `mcp/*` | 复用，安全策略迁移为配置 |
| Session | `core/session` | 适配：领域状态 + DSH 事件流 |
| Sandbox | `sandbox/*`、`guard/*` | 适配：迁移安全策略 |
| Scheduler | `schedule/*`、`dsh-loop` | 适配：长周期科研任务 |
| Workflow（通用编排） | `workflow/*`、`dsh_workflow` | 适配：对接领域阶段 |
| Subagent / Team | `subagent/*`、`team/agent-team` | 适配：领域 Agent 角色 |
| Office 渲染（辅助） | `office-kit`、`tool-office` | 复用：预览/转换（非模板导出） |

## 4. 科研领域层（Research Domain Layer，KEEP/ADAPT）

领域层是 ResearchForge 的核心，**独立于 DSH 实现**，通过一组稳定领域接口向上提供能力，向下经 DSH Adapter 调用底层。

### 4.1 领域 Agent（Agent 定义保留，执行循环走 DSH）

| 领域 Agent | 职责 | 来源 |
| --- | --- | --- |
| Literature Agent | 文献检索、组织、摘要 | KEEP（`agent_registry` 中 literature-agent） |
| Research Planning Agent | 研究计划、任务分解 | KEEP（research-planner） |
| Academic Writing Agent | 论文撰写 | KEEP（writing-agent + `thesis/writing.py`） |
| Citation Verification Agent | 引用真实性验证 | KEEP（citation-agent + `research/verifier.py`） |
| ClaimVerifier | 论点证据核验（四类裁决） | KEEP（核心，`thesis/claim_verifier.py`） |
| Experiment Analysis Agent | 实验分析、实测指标 | KEEP（data-agent + `research/skills.py`） |
| Academic Review Agent | 多角色交叉评审 | KEEP（reviewer-agent + `thesis/review_engine.py`） |
| Document Generation Agent | 学校模板 Word/PDF 导出 | KEEP（formatting-agent + `thesis/docx.py`） |

**边界**：领域 Agent 的**定义、提示词、工具白名单、输入/输出 schema、领域策略**保留在 ResearchForge；**执行循环**交给 DSH。领域 Agent 作为 DSH 的 subagent/preset 挂载。

### 4.2 领域能力服务（独立可替换）

- **Evidence Graph Service**：证据账本与图谱（`thesis/evidence*.py`），KEEP。
- **ClaimVerifier Service**：双引擎论点核验，KEEP。
- **Literature Service**：Crossref/OpenAlex/arXiv + 溯源 + 核验，KEEP，可扩展多源。
- **Writing Service**：论文生成，KEEP。
- **Document Service**：学校模板 Word 导出，KEEP（DSH office-kit 仅作预览/转换辅助）。
- **Review Service**：多角色评审，KEEP。
- **Number/Citation Verifier**：数字与引用核验，KEEP。

## 5. 产品层（Research UI，KEEP + ADAPT）

- **独立科研项目管理界面**：保留 ResearchForge 现有科研工作台 UI（19 页面），聚焦科研项目。
- **自然语言创建科研项目**：保留 Research Director 语义，底层经 DSH orchestrator。
- **多模型供应商选择**：复用 DSH 多路由，UI 暴露供应商/模型选择。
- **多 Agent 协作执行**：UI 展示多智能体协作，底层接 DSH 多智能体。
- **论文全流程工作流**：领域阶段工作流保留，UI 展示进度。
- **任务进度与执行日志**：UI 消费 DSH 会话事件流 + 领域事件。
- **文献引用证据**：UI 展示证据图谱与引用证据，领域层提供。
- **论文质量报告**：UI 展示 ClaimVerifier 与评审结果，领域层提供。
- **Word/PDF 导出**：领域 Document Service 提供。

## 6. 接口边界设计（避免紧耦合）

**核心原则**：ResearchForge 与 DSH **仅通过一个适配层（DSH Adapter）耦合**，领域层不直接依赖 DSH 内部 API。

### 6.1 Research Domain API（领域层对外，稳定）

领域层向 UI 暴露稳定接口，UI 不感知底层是 DSH 还是自研：

```text
ResearchDomainAPI
  · createProject(title, direction, degree) → Project
  · startWorkflow(projectId, degree, dataset) → Run
  · resumeWorkflow(runId, decision) → Run
  · verifyClaims(claimIds) → VerificationReport
  · generateManuscript(outline, references) → Document
  · exportDocument(docId, template, format) → Artifact
  · reviewManuscript(docId) → ReviewReport
  · getEvidenceGraph(projectId) → EvidenceGraph
  · searchLiterature(query, limit) → Source[]
```

### 6.2 DSH Adapter（唯一耦合点，向内）

领域层通过适配层调用 DSH，适配层封装 DSH 的 Cordis/插件/会话 API：

```text
DSHAdapter
  · runAgent(agentPreset, prompt, workspace) → RunHandle
  · selectModel(agentId, overrides) → ModelRoute
  · listTools(scope) → ToolSpec[]
  · loadSkill(skillId) → Instructions
  · startMcp(serverId) → ServerHandle
  · subscribeEvents(runId) → EventStream
  · startWorkflow(spec) → WorkflowHandle
  · spawnSubagent(parent, preset) → SubagentHandle
```

**适配层职责**：

- 封装 DSH 版本差异（锁定版本，隔离不兼容变更）。
- 将 ResearchForge 领域事件翻译为 DSH 会话事件，反之亦然。
- 承载安全策略（将 RF 的命令/写入/审批策略映射为 DSH 沙箱/审批配置）。
- **是 ResearchForge 中唯一允许 import DSH 内部 API 的模块**（类比现有 `runtime/adapters/openhands/adapter.py` 作为唯一 import OpenHands SDK 的模块的设计）。

### 6.3 事件契约（跨层解耦）

保留 ResearchForge 的 `rf.task.event.v1` 事件契约作为**领域事件**，与 DSH 会话事件通过适配层双向映射，UI 只消费领域事件，不直接依赖 DSH 事件格式。

### 6.4 依赖方向

```text
Research UI  →  Research Domain API  →  Domain Services  →  DSH Adapter  →  DSH Harness
   （只依赖领域接口）   （领域实现）      （领域能力）      （唯一耦合点）    （复用）
```

领域层**不反向依赖** UI 与 DSH 内部；DSH 升级只影响适配层，领域层与 UI 保持稳定。

## 7. 关键设计决策

1. **进程级集成，非代码级合并**：DSH 为 Node 运行时，ResearchForge 领域层为 Python。集成采用 **DSH sidecar（Node）+ ResearchForge 领域层（Python）** 通过本地事件流/SDK 通信，避免语言栈混合。
2. **版本锁定**：DSH 处于 developer preview，必须**锁定版本**（当前 `0.2.3-alpha.2`，插件对齐 `0.2.2-rc.5`），适配层隔离升级影响。
3. **领域层独立可替换**：领域层与 DSH 解耦，未来可换底层 Harness 而领域能力不受影响；反之亦然。
4. **论文能力零回归**：迁移全程保留自研领域层，论文生成、Word 导出、ClaimVerifier **不随 Harness 切换而改变**。
5. **安全策略不降级**：RF 成熟的三态授权、schema 哈希、插件 digest allow-list、SSRF 防护，迁移为 DSH 沙箱/审批配置，**安全语义不降低**。

## 8. 目标架构与现状差异

| 维度 | 现状 | 目标 |
| --- | --- | --- |
| Agent 循环 | OpenHands SDK 自研 | DSH agent-loop（复用） |
| 模型 | 单一供应商薄适配 | DSH 多 provider（复用） |
| 插件/MCP/Skills | 自研 | DSH 体系（复用/适配） |
| 多智能体 | 自研 DAG 调度 | DSH 多智能体 + 领域角色（适配） |
| 领域能力 | 与 Harness 同库耦合 | 独立领域层，接口隔离 |
| 关注点 | 通用 Harness + 领域 | **聚焦领域**，通用层复用 |

> 迁移如何分阶段落地见 `MIGRATION_ROADMAP.md`；风险见 `RISK_REGISTER.md`。

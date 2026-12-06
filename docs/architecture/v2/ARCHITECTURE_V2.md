# ResearchForge 架构 V2.0

> 将 ResearchForge 从"独立论文生成 Agent"升级为"基于成熟 Harness 基础设施的专业科研 Agent 平台"。
> 核心定位：**ResearchForge = Research Product + Research Orchestrator + Domain Intelligence + Pluggable Agent Runtime**。
> 依据：`ARCHITECTURE_BASELINE_V2.md`（代码基线复核）与既有八份审计报告。审计日期：2026-11-26。未验证项标注 `NOT VERIFIED`。

## 1. 设计目标与原则

**目标**：

1. 用户只使用 ResearchForge（**一个安装包、一个产品界面**）。
2. DSH 负责通用 Agent 执行；ResearchForge 负责科研领域能力与任务编排。
3. Python 负责科研领域服务；Node.js/TS 负责 DSH Runtime。
4. 支持多模型、多 Agent、Skills、MCP。
5. 支持科研任务持久化、中断恢复与审计。
6. 支持真实文献检索、引用核验与论文交付。
7. **不因引入 DSH 破坏已有科研功能**。

**原则**：

- **Runtime 可替换**：底层 Harness 是可插拔实现，DSH 为首选，非强制绑定。
- **分层解耦**：各层通过明确接口交互，禁止跨层直接依赖内部结构。
- **复用优先**：已有科研核心能力保留强化，**不允许无理由重新开发**。
- **先基础后功能**：先建立可靠的架构与集成基础，再逐步开发产品能力。
- **安全不降级**：不为集成便利降低 DSH 原有安全策略。

## 2. 五层架构总览

```text
┌──────────────────────────────────────────────────────────────────┐
│  L5 Product Experience Layer  （产品体验层，ResearchForge 自研）│
│  Desktop/Web · 对话式建项目 · 任务中心 · Agent 面板 · 模型中心   │
│  文献知识库 · 证据审查 · 论文编辑交付 · 调用监控                   │
└────────────────────────────────┬─────────────────────────────────┘
                                 │ Research Domain API + 领域事件
┌────────────────────────────────┴─────────────────────────────────┐
│  L4 Research Domain Layer  （科研领域层，ResearchForge 自研强化）│
│  Literature · Planning · ClaimVerifier · Evidence Graph ·        │
│  Citation Verification · Academic Writing · Review ·              │
│  Experiment Analysis · Thesis Template · DOCX/PDF Export         │
└────────────────────────────────┬─────────────────────────────────┘
                                 │ 领域工具 + 领域服务调用
┌────────────────────────────────┴─────────────────────────────────┐
│  L3 Orchestration & Governance Layer （编排治理层，新增重点）    │
│  Research Orchestrator · Durable Task Engine · State Machine ·   │
│  Dependency Graph · Checkpoint · Human Approval · Quality Gate · │
│  Retry Policy · Cancellation · Execution Audit                   │
└────────────────────────────────┬─────────────────────────────────┘
                                 │ AgentRuntime 抽象（唯一耦合点）
┌────────────────────────────────┴─────────────────────────────────┐
│  L2 Agent Runtime Layer  （Agent 运行时，优先 DSH）               │
│  Agent Runtime · 执行循环 · 模型适配 · 工具调用 · Skills · MCP · │
│  多 Agent · 权限沙箱 · Runtime 会话                              │
└────────────────────────────────┬─────────────────────────────────┘
                                 │ 基础设施服务
┌────────────────────────────────┴─────────────────────────────────┐
│  L1 Infrastructure Layer  （基础设施层）                         │
│  数据库 · 文件存储 · 模型供应商 API · 文献 API · 日志监控 ·      │
│  密钥管理 · 外部服务连接                                         │
└──────────────────────────────────────────────────────────────────┘
```

## 3. L1 Infrastructure Layer（基础设施层）

**职责**：提供底层资源与外部连接，不含业务逻辑。

| 能力 | 现状/设计 | 说明 |
| --- | --- | --- |
| 数据库 | PostgreSQL（云端）/ SQLite（桌面） | RF 生产数据库，**DSH 不直写** |
| 文件存储 | 项目工作区 + artifact 表 | 项目级隔离 |
| 模型供应商 API | DeepSeek（默认，可配置） | 经 L2 模型适配接入 |
| 文献检索 API | Crossref/OpenAlex/arXiv | 领域层调用 |
| 日志与监控 | sidecar 日志 + audit 表 + llm_call_log | 见可观测性设计 |
| 密钥管理 | env + DPAPI（Windows）存名 | 见安全架构 |
| 外部服务连接 | MCP 服务器、浏览器、外部 API | 经 MCP/工具边界 |

**边界**：L1 不感知科研业务，不感知 Agent 语义。

## 4. L2 Agent Runtime Layer（Agent 运行时层）

**职责**：通用 Agent 执行能力。**优先使用 DSH，ResearchForge 不重复建设。**

**包含**：

- Agent Runtime（执行循环）—— DSH `core/agent-loop`。
- 模型适配 —— DSH `llm/*`（多 provider）。
- 工具调用 —— DSH `core/tools` + 工具包。
- Skills —— DSH `skill/*`。
- MCP —— DSH `mcp/*`。
- 多 Agent 执行 —— DSH `subagent/*`、`team/agent-team`。
- 执行权限与沙箱 —— DSH `sandbox/*`、`guard/*`。
- Runtime 会话 —— DSH `core/session`。

**关键约束**：

- **Runtime 可替换**：L3 仅依赖 `AgentRuntime` 抽象接口，不依赖 DSH 内部 API。未来可接入其他 Harness。
- **过渡期**：当前 Runtime 为 OpenHands SDK（`runtime/adapters/openhands/`），经 `AgentRuntime` 抽象暴露；DSH 集成稳定后切换，**保留回退**。
- **DSH 决定 Agent 如何执行**。

> 接口设计见 `RUNTIME_ADAPTER_DESIGN.md`。

## 5. L3 Orchestration & Governance Layer（编排治理层）

**职责**：**本次新增重点**。决定科研任务"是什么、何时执行、是否允许进入下一阶段"。

**包含 10 个组件**：

| 组件 | 职责 | 现状/设计 |
| --- | --- | --- |
| Research Orchestrator | 理解需求、生成计划、分配任务、协调执行、处理异常、门禁决策 | 基于现有 Orchestrator/DAG 强化 |
| Durable Task Engine | 持久化科研任务管理、状态持久化、恢复、幂等 | 基于现有任务表强化（见专项） |
| Task State Machine | 合法状态转换 | 现有 `supervisor/state.py` 扩展 |
| Task Dependency Graph | 任务依赖、并发 | 现有 `dag_scheduler.py` 抽象 |
| Checkpoint Manager | 断点续跑 | 现有 LangGraph checkpoint 抽象 |
| Human Approval Gate | 人工审批 | 现有 approvals 表 |
| Quality Gate | 质量门禁 | 接入质量系统（L4/第七阶段） |
| Retry Policy | 重试 | 现有 DAG 节点重试扩展 |
| Cancellation Manager | 任务取消 | 现有取消逻辑抽象 |
| Execution Audit | 执行审计 | 现有 audit 表 + 事件日志 |

**关键边界**：

- **DSH 决定 Agent 如何执行；ResearchForge 决定科研任务是什么、何时执行、是否允许进入下一阶段。**
- L3 是唯一编排层，**不直接调用 DSH 内部模块**，仅经 `AgentRuntime` 抽象。

> 详见 `RESEARCH_ORCHESTRATOR.md`、`DURABLE_TASK_ENGINE.md`。

## 6. L4 Research Domain Layer（科研领域层）

**职责**：保留并强化现有科研核心能力。**优先复用已有实现，不允许无理由重新开发。**

**包含能力**（对应现有源码）：

| 能力 | 现有实现 | 处理方式 |
| --- | --- | --- |
| Literature Retrieval | `thesis/literature.py` | 保留，可扩展多源 |
| Literature Analysis | 文献核验 `literature_verify.py` | 保留 |
| Research Planning | `harness/agent_registry.py` planner + `orchestrator.py` | 保留，纳入 Orchestrator |
| ClaimVerifier | `thesis/claim_verifier.py` | **保留，核心** |
| Evidence Graph | `thesis/evidence_graph.py`、`evidence.py` | **保留，核心** |
| Citation Verification | `research/verifier.py`、`literature_verify.py` | 保留 |
| Academic Writing | `thesis/writing.py` | 保留 |
| Academic Review | `thesis/review_engine.py`、`review.py` | 保留 |
| Experiment Analysis | `research/skills.py` | 保留 |
| Thesis Template Engine | `thesis/model.py`、`numbering.py` | 保留 |
| DOCX/PDF Export | `thesis/docx.py`、`pdf.py` | 保留 |

**领域 Agent**（初期）：Research Coordinator + Literature Agent + Writing Agent + Review Agent。

**关键约束**：

- ClaimVerifier、DOI 检查、PDF 解析、Word 导出**作为确定性工具**，**不应无理由包装成额外 Agent**。
- L4 通过领域工具/服务向 L3 提供能力，**不直接依赖 L2 内部**。

> 详见 `RESEARCH_ORCHESTRATOR.md`。

## 7. L5 Product Experience Layer（产品体验层）

**职责**：保留 ResearchForge 独立产品界面。**用户不应直接操作 DSH Desktop 或 DSH CLI。**

**包含**：

- Desktop / Web。
- 对话式科研项目创建。
- 科研项目管理。
- 科研任务中心。
- Agent 执行面板。
- 模型管理中心。
- 文献知识库。
- 证据审查界面。
- 论文编辑和交付中心。
- 调用监控中心。

**关键约束**：L5 只消费 L3/L4 的领域事件与领域 API，**不感知底层是 DSH 还是自研 Runtime**。

## 8. 分层交互与依赖方向

```text
L5 Product   →  Research Domain API / 领域事件   →  L4/L3
L4 Domain    →  领域工具/服务                     →  L3（经 AgentRuntime 调用领域工具执行）
L3 Orchestration → AgentRuntime 抽象              →  L2
L2 Runtime   →  基础设施服务                      →  L1
```

**依赖规则**：

- 上层依赖下层**接口**，不依赖内部实现。
- **唯一跨进程耦合点**：L3 与 L2 之间的 `AgentRuntime` 抽象（经明确协议接口，见 `RUNTIME_ADAPTER_DESIGN.md`）。
- L4 领域层**不反向依赖** L2 内部；L5 **不直接操作** DSH。

## 9. Runtime 可替换性设计

**目标**：ResearchForge 保持 Runtime 可替换，DSH 为首选但不强制绑定。

- L3 只依赖 `AgentRuntime` 抽象接口（`create_task/execute_task/get_task_status/get_events/cancel_task/get_result/health_check`）。
- `DSHAdapter` 是首选实现；可存在 `OpenHandsAdapter`（过渡期）与其他 Harness 适配器。
- 运行时选择通过配置注入，**切换不改动 L3/L4/L5**。
- **P1 探针通过前，`DSHAdapter` 不得标记为生产可用。**

> 详见 `RUNTIME_ADAPTER_DESIGN.md`。

## 10. 与既有架构（V1）的关系

| 维度 | V1（现状） | V2（目标） |
| --- | --- | --- |
| 架构分层 | Harness + 领域同库耦合 | 五层明确分离 |
| Runtime | OpenHands SDK 硬耦合 | `AgentRuntime` 抽象，可替换 |
| 编排治理 | 分散（Orchestrator/DAG/工作流） | 统一 L3 编排治理层 |
| 模型 | 两条直连 LiteLLM，单供应商 | 统一模型网关（L2/模型策略） |
| 质量 | quality_evaluator 单点 | 五层科研质量体系 |
| 观测 | llm_call_log 等分散 | 整合三层追踪可观测性 |
| 数据所有权 | 未明确 | RF vs DSH 边界明确 |

**迁移原则**：**不推倒重写**。V1 已有资产（任务状态机、DAG、证据、质量、成本）在 V2 中**复用 + 抽象 + 补强**，通过 P1–P8 阶段渐进演进。

> 实施阶段见 `IMPLEMENTATION_ROADMAP.md`；组件细节见各专项文档；风险见 `RISK_REGISTER.md`（既有）与实施报告。

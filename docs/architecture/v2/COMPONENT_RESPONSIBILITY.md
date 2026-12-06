# 组件职责说明（V2.0）

> 明确五层架构中各组件的职责、边界与依赖，防止职责重叠与越层依赖。依据 `ARCHITECTURE_V2.md`。审计日期：2026-11-26。

## 1. 职责分配原则

1. **单一职责**：每个组件只负责一类事情，不越层。
2. **接口隔离**：跨层只通过接口交互，不暴露内部数据结构。
3. **数据所有权明确**：谁拥有、谁写入、谁只读，见 `DATA_OWNERSHIP.md`。
4. **DSH 管执行，RF 管编排**：DSH 决定 Agent 如何执行；RF 决定科研任务是什么、何时执行、是否进入下一阶段。

## 2. L1 基础设施层组件

| 组件 | 职责 | 拥有者 | 备注 |
| --- | --- | --- | --- |
| Database | 持久化 RF 业务数据 | ResearchForge | DSH **不直写** |
| File Storage | 项目工作区、交付文件 | ResearchForge | 项目级隔离 |
| Model Supplier API | 模型供应商接入 | L2 经此接入 | 默认 DeepSeek，可配置 |
| Literature API | 文献检索外部接口 | ResearchForge | Crossref/OpenAlex/arXiv |
| Logging & Monitoring | 日志采集、指标 | ResearchForge | 三层追踪见可观测性 |
| Secret Management | API Key 加密与存取 | ResearchForge | env + DPAPI 存名 |
| External Connections | MCP/外部服务连接 | ResearchForge | 经 MCP/工具边界 |

## 3. L2 Agent 运行时层组件（优先 DSH）

| 组件 | 职责 | 实现 | RF 职责 |
| --- | --- | --- | --- |
| Agent Runtime | Agent 执行循环 | DSH `core/agent-loop` | **不重复建设** |
| Model Adapter | 模型协议适配 | DSH `llm/*` | 提供模型策略，不建第二个网关 |
| Tool Registry | 工具注册与调度 | DSH `core/tools` | 领域工具经此注册 |
| Skills | 技能解析与加载 | DSH `skill/*` | 迁移内置技能内容 |
| MCP | MCP 客户端/管理 | DSH `mcp/*` | 迁移安全策略为配置 |
| Multi-Agent | 多智能体执行 | DSH `subagent/*`、`team` | 领域 Agent 角色映射 |
| Sandbox & Guard | 权限与沙箱 | DSH `sandbox/*`、`guard/*` | **安全策略不降级** |
| Runtime Session | Runtime 会话 | DSH `core/session` | RF 仅存必要 ID/映射 |

**RF 在 L2 的唯一职责**：通过 `AgentRuntime` 抽象（`DSHAdapter`）调用，**不直接操作 DSH 内部**。

## 4. L3 编排治理层组件

| 组件 | 职责 | 现状/实现 |
| --- | --- | --- |
| Research Orchestrator | 理解需求、生成计划、分配任务、检查依赖、协调执行、处理异常、门禁决策 | 强化现有 `orchestrator.py`/DAG |
| Durable Task Engine | 科研任务持久化、状态管理、恢复、幂等、依赖、日志 | 强化现有 `tasks`/`runs`/`dag_*` 表 |
| Task State Machine | 合法状态转换与持久化 | 扩展 `supervisor/state.py` |
| Task Dependency Graph | 任务依赖关系与并发调度 | 抽象 `dag_scheduler.py` |
| Checkpoint Manager | 断点续跑 | 抽象 LangGraph checkpoint |
| Human Approval Gate | 人工审批决策 | 复用 `approvals` 表 |
| Quality Gate | 阶段质量门禁 | 接入质量系统 |
| Retry Policy | 失败重试策略 | 扩展 DAG 节点重试 |
| Cancellation Manager | 任务取消与进程清理 | 抽象现有取消逻辑 |
| Execution Audit | 执行审计与可追溯 | 复用 `audit` 表 + 事件日志 |

**关键边界**：

- L3 **不调用 DSH 内部模块**，仅经 `AgentRuntime` 抽象。
- L3 **不持有科研领域业务逻辑**（领域逻辑在 L4）。
- **DSH 决定执行方式，RF 决定任务编排与门禁。**

## 5. L4 科研领域层组件

| 组件 | 职责 | 现状实现 | 处理方式 |
| --- | --- | --- | --- |
| Literature Retrieval | 文献检索 | `thesis/literature.py` | 保留，可扩展 |
| Literature Analysis | 文献核验/去重/分类 | `literature_verify.py` | 保留 |
| Research Planning | 研究计划 | `agent_registry` planner | 保留，纳入 Orchestrator |
| ClaimVerifier | 论点证据核验 | `claim_verifier.py` | **保留核心** |
| Evidence Graph | 证据图谱 | `evidence_graph.py` | **保留核心** |
| Citation Verification | 引用核验 | `research/verifier.py` | 保留 |
| Academic Writing | 论文撰写 | `writing.py` | 保留 |
| Academic Review | 多角色评审 | `review_engine.py` | 保留 |
| Experiment Analysis | 实验分析 | `research/skills.py` | 保留 |
| Thesis Template Engine | 模板/编号 | `model.py`、`numbering.py` | 保留 |
| DOCX/PDF Export | 文档导出 | `docx.py`、`pdf.py` | 保留 |

**领域 Agent（初期）**：Research Coordinator、Literature Agent、Writing Agent、Review Agent。

**关键边界**：

- ClaimVerifier、DOI 检查、PDF 解析、Word 导出为**确定性工具**，**不包装成额外 Agent**。
- L4 向 L3 提供**领域工具/服务**，不直接依赖 L2 内部。

## 6. L5 产品体验层组件

| 组件 | 职责 |
| --- | --- |
| Desktop/Web | 产品载体，一个安装包一个界面 |
| 对话式建项目 | 自然语言创建科研项目 |
| 项目管理 | 科研项目管理 |
| 任务中心 | 科研任务列表/进度 |
| Agent 执行面板 | 多 Agent 协作可视化 |
| 模型管理中心 | 模型/供应商选择与配置 |
| 文献知识库 | 文献检索/收藏/去重 |
| 证据审查界面 | 证据图谱/Claim 核验展示 |
| 论文编辑交付中心 | 论文编辑、Word/PDF 导出 |
| 调用监控中心 | 成本/成功率/Token 监控 |

**关键边界**：L5 **只消费领域 API 与领域事件**，**不直接操作 DSH Desktop/CLI**，**不感知底层 Runtime 实现**。

## 7. 职责冲突防护

| 潜在冲突 | 防护 |
| --- | --- |
| RF 与 DSH 各建模型网关 | 模型适配统一走 DSH L2；RF 仅保留模型策略/预算/统计（见 `MODEL_GATEWAY_DESIGN.md`） |
| RF 与 DSH 都管任务状态 | 科研任务状态归 RF L3；DSH 只管 Runtime 执行状态；RF 仅存必要 ID |
| Python 直接管理 DSH 会话 | **禁止**；跨进程仅经 `AgentRuntime` 协议接口 |
| DSH 直写 RF 生产库 | **禁止**；DSH 只输出事件/ID，RF 侧落库 |
| 领域能力被包装成冗余 Agent | 确定性能力保持为工具，不包装成 Agent |
| 安全策略被集成便利稀释 | 迁移为 DSH 沙箱/审批配置，安全测试回归作为验收硬条件 |

## 8. 组件依赖图

```text
L5 Product
   │ 领域 API / 领域事件
   ▼
L4 Domain Intelligence ──领域工具/服务──► L3 Orchestration
                                           │
                                           │ AgentRuntime 抽象
                                           ▼
                                       L2 Agent Runtime (DSH)
                                           │
                                           │ 基础设施服务
                                           ▼
                                          L1 Infrastructure
```

依赖方向单向向下；任何反向依赖（如领域层调用 DSH 内部、产品层操作 DSH）均为**违规**。

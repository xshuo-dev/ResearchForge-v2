# IMPLEMENTATION ROADMAP — V2 分阶段实施路线

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_V2.md`、`RUNTIME_ADAPTER_DESIGN.md`、`DURABLE_TASK_ENGINE.md`、
> `RESEARCH_ORCHESTRATOR.md`、`MODEL_GATEWAY_DESIGN.md`、`RESEARCH_QUALITY_SYSTEM.md`、`OBSERVABILITY_DESIGN.md`、
> `DATA_OWNERSHIP.md`、`SECURITY_ARCHITECTURE.md`
> 状态：规划（Plan）。**全部阶段未实施，标 `NOT VERIFIED`。** 审计日期：2026-11-26。
> 参考：`docs/audit/MIGRATION_ROADMAP.md`、`docs/audit/RISK_REGISTER.md`。

## 0. 总原则

- **不跳过前置阶段**：P1 未通过，`DSHAdapter` **不得**标记 production-ready，不得默认启用。
- **不破坏现有能力**：任何阶段不得删除科研代码、切换模型、改写 Agent 链、禁用沙箱。
- **每阶段可回滚**：改动附正向 + 回滚，回滚不依赖后续阶段。
- **测试先行**：每阶段验收以**真实测试**为准，未测试不得声明完成。
- **默认 Runtime 仍为 OpenHands**，DSH 仅在 P1 通过后逐步启用。

## 阶段总览（严格遵循任务书 P1–P8 顺序，不得跳过前置）

| 阶段 | 主题（任务书原文） | 核心产出 | 前置 |
| --- | --- | --- | --- |
| P1 | DSH 集成探针、版本锁定、双运行时隔离验证 | DSHAdapter 可行性结论 | — |
| P2 | Runtime Adapter、接口契约和统一事件协议 | 统一适配接口 + 双实现 | P1 |
| P3 | Durable Task Engine 和任务恢复机制 | 任务状态扩展 + checkpoint | P2 |
| P4 | Research Domain 工具接入 | 领域工具接线 + 知识库 | P3 |
| P5 | Research Orchestrator 和质量门禁 | Coordinator + 五层质量门禁 | P3, P4 |
| P6 | 模型策略、成本控制和可观测性 | 统一模型网关 + 三层追踪 | P2（接口就绪） |
| P7 | 多 Agent 工作流与用户体验整合 | 多 Agent 编排 + 产品 UI | P5, P6 |
| P8 | 端到端测试、性能、安全和发布验收 | E2E + 性能/安全验收 | P7 |

## P1 — DSH 集成探测 + 版本锁定 + 双 Runtime 隔离

- **目标**：验证 DSH 是否可作为 Runtime 落地；锁定版本；建立双 Runtime 隔离，**不改变线上默认**。
- **涉及文件**：新增 `runtime/harness/runtime_adapter.py`（接口）、`runtime/adapters/dsh/adapter.py`（探测实现）、
  配置项 `runtime.adapter`；`docs/adr/0009-*.md`（新增 ADR）。
- **依赖关系**：无（首个阶段）。依赖 DSH 版本与兼容性证据（`docs/audit/DSH_ECOSYSTEM_RESEARCH.md`）。
- **实施步骤**：
  1. 在**独立临时目录**克隆/核查 DSH，确认版本、许可证、依赖。
  2. 锁定 DSH 目标版本，记录兼容性矩阵（`PLUGIN_COMPATIBILITY_MATRIX.md`）。
  3. 实现最小 `DSHRuntimeAdapter` 探测：`health_check` + 单任务 `create_task/execute_task/get_task_status`。
  4. 建立双 Runtime 隔离：`runtime.adapter=openhands|dsh` 配置切换，默认 `openhands`。
  5. 验证隔离：两 Runtime 并存互不干扰，DSH 不直写 RF 生产库。
- **测试方案**：隔离测试、健康探测测试、最小任务冒烟测试（**真实执行，不 mock**）。
- **验收标准**：DSH 可驱动单任务真实执行；版本锁定生效；默认行为不变；无生产库写入。
- **回滚方案**：移除 `runtime.adapter=dsh` 配置，回退默认 `openhands`；删除探测实现，无业务影响。

## P2 — AgentRuntime 接口收敛

- **目标**：落地 `AgentRuntime` 7 方法接口，收敛 OpenHands 执行到统一适配层。
- **涉及文件**：`runtime/harness/runtime_adapter.py`、`runtime/adapters/openhands/adapter.py`（收敛到接口）、
  `RUNTIME_ADAPTER_DESIGN.md` 落地。
- **依赖关系**：P1。
- **实施步骤**：
  1. 定义 `AgentRuntime` 协议与数据契约（`TaskSpec`/`RuntimeEvent`/`RuntimeStatus`/`RuntimeHealth`/`TaskResult`）。
  2. `OpenHandsRuntimeAdapter` 包裹现有执行循环，映射到 7 方法。
  3. 领域代码改为**仅依赖接口**，不 import Runtime 内部。
- **测试方案**：接口契约测试、双实现一致性测试、状态映射测试。
- **验收标准**：两实现共享同一契约用例集通过；无领域代码直接依赖 Runtime 内部。
- **回滚方案**：恢复 `adapter.py` 原调用路径（保留原实现备份），领域代码回退。

## P3 — 持久化任务引擎

- **目标**：扩展任务实体与状态，落地 checkpoint 续跑与恢复。
- **涉及文件**：`runtime/supervisor/state.py`（复用，不重写）、`runtime/sidecar/store.py`（**仅 `ADD COLUMN`** 增量迁移）、
  新增迁移脚本（正向 + 回滚）。
- **依赖关系**：P2。
- **实施步骤**：
  1. 增量加列：`parent_task_id`/`current_stage`/`runtime_id`/`runtime_session_id`/`completed_at`/`checkpoint`/`result`/`approval_status`。
  2. 状态映射（设计态 ↔ 现有 `TaskState`），**不新增并行状态体系**。
  3. checkpoint 读写与 `resume` 续跑。
  4. 恢复巡检：启动时识别非终态任务。
- **测试方案**：状态机测试、幂等测试、恢复测试、checkpoint 测试、取消收敛测试。
- **验收标准**：十项要求全部满足；迁移不破坏既有任务数据。
- **回滚方案**：执行回滚迁移（`DROP COLUMN` 新增列，保留原列），任务数据无损。

## P4 — Research Domain 工具接入

- **目标**：将科研领域能力（文献、证据、核验、写作、导出）接入领域层，保持确定性工具边界，落地知识库。
- **涉及文件**：`runtime/thesis/literature.py`、`literature_verify.py`、`evidence_graph.py`、`claim_verifier.py`、
  `review_engine.py`、`quality_evaluator.py`、`docx.py`、`pdf_extractor.py`（**复用为主，仅接线**）、知识库检索层。
- **依赖关系**：P3（任务引擎就绪后，领域工具需经任务执行）。
- **实施步骤**：
  1. 领域工具经 `TaskSpec.tool_grants` 暴露为确定性工具（**不升级为 Agent**）。
  2. 文献检索 + 知识库（去重/版本化/原文定位/关键词 + 向量检索/权限隔离）接入。
  3. ClaimVerifier / DOI 核验 / PDF 提取 / Word 导出作为工具接线。
  4. 领域工具调用经任务引擎登记与追踪。
- **测试方案**：文献真实性、证据绑定、DOI/PDF/Word 工具测试、知识库去重/权限/检索测试。
- **验收标准**：领域工具经任务可调用；知识库能力可用；**现有论文生成能力无回归**。
- **回滚方案**：领域工具回退到直连调用，知识库回退到结构化检索。

## P5 — Research Orchestrator 和质量门禁

- **目标**：落地 Research Coordinator（目标解析、拆解、派发、聚合、门禁）与五层质量门禁。
- **涉及文件**：`runtime/harness/orchestrator.py`、`agent_registry.py`、`dag_scheduler.py`（复用）、
  新增 Coordinator 与并发闸门、`RESEARCH_QUALITY_SYSTEM.md` 落地。
- **依赖关系**：P3、P4。
- **实施步骤**：
  1. Coordinator 目标解析 + 任务拆解（复用 `HarnessOrchestrator.plan`）。
  2. DAG 派发（复用 `DagScheduler`），上下文隔离、交接、依赖、追踪。
  3. 并发闸门：默认 2–3，可配置，与预算联动。
  4. 五层质量门禁（L1–L5）集成，交付前强制过门。
- **测试方案**：拆解正确性、隔离、交接、并发闸门、失败传播、审批门、分层门禁测试。
- **验收标准**：多 Agent 编排可执行；并发不超限；质量门禁生效；工具未误升级为 Agent。
- **回滚方案**：并发上限调回保守值；质量门禁降级为"仅报告不阻断"。

## P6 — 模型策略、成本控制和可观测性

- **目标**：收敛两条 LiteLLM 直连路径到统一模型网关，贯通三层追踪，落地成本控制。
- **涉及文件**：`runtime/thesis/writing.py`、`runtime/harness/orchestrator.py`（内部改走网关，**签名与返回不变**）、
  新增 `runtime/harness/model_gateway.py`、复用 `runtime/costguard/`、`runtime/llm_provider.py`、`runtime/research/budget.py`。
- **依赖关系**：P2（`AgentRuntime` 接口就绪，网关供其调用）。
- **实施步骤**：
  1. 实现 `ModelGateway.complete()`，承载模型元数据、路由、限额、预算、追踪。
  2. 两条直连路径改调网关，保持行为等价。
  3. 三层追踪贯通（`request_id`/`trace_id`）与可观测性中心。
  4. 成本控制：预算闸门、成本一致性校验、token 统计。
- **测试方案**：入口收敛测试、路由优先级测试、限额/降级/预算测试、追踪测试、密钥安全测试。
- **验收标准**：无新增直连；默认模型不变；日志无 key/正文；成本可追溯。
- **回滚方案**：两条路径回退直连（保留网关旁路开关），模型配置不变。

## P7 — 多 Agent 工作流与用户体验整合

- **目标**：多 Agent 工作流端到端整合 + 独立产品界面。
- **涉及文件**：`runtime/thesis/research_workflow.py`（工作流复用）、`runtime/harness/dag_scheduler.py`（多 Agent）、
  `apps/desktop`、`apps/web`、`packages/workbench-ui`（复用现有 UI 基座）。
- **依赖关系**：P5、P6。
- **实施步骤**：
  1. 多 Agent 工作流端到端跑通（文献→证据→核验→写作→评审→质量→交付）。
  2. 产品界面：科研项目管理、对话式建项目、任务中心、Agent 面板、模型中心。
  3. 证据审查、质量报告、论文编辑交付、Word/PDF 导出。
  4. **用户不直接操作 DSH Desktop/CLI**，仅经 ResearchForge 界面。
- **测试方案**：多 Agent 工作流测试、UI 回归、导出正确性、权限隔离测试。
- **验收标准**：一个安装包、一个产品界面；多 Agent 工作流跑通；**无回归**。
- **回滚方案**：UI 功能开关回退；多 Agent 回退到单 Agent 直连执行。

## P8 — 端到端测试、性能、安全和发布验收

- **目标**：端到端、性能、安全与发布验收。
- **涉及文件**：`tests/`（新增 E2E/性能/安全用例）、`docs/audit/`（验收报告）。
- **依赖关系**：P7。
- **实施步骤**：
  1. 端到端真实模型论文生成验收（**真实调用，不 mock**）。
  2. 性能测试：并发、大任务、长流程。
  3. 安全测试：鉴权、隔离、路径逃逸、MCP 授权、密钥红线。
  4. 发布验收：全量回归 + 回滚预案验证。
- **测试方案**：端到端真实模型测试、性能基准、安全用例全量、全量回归。
- **验收标准**：E2E 真实跑通；性能达标；安全用例通过；**无伪造、无回归**。
- **回滚方案**：发布门未过则不发版，回退上一稳定版本。
- **实施步骤**：
  1. 独立科研项目管理界面、自然语言建项目。
  2. 多模型供应商选择、多 Agent 面板、任务进度与执行日志。
  3. 文献引用证据、论文质量报告、Word/PDF 导出。
  4. 端到端真实模型论文生成验收。
- **测试方案**：端到端真实模型测试、UI 回归、导出正确性测试。
- **验收标准**：一个安装包、一个产品界面；论文全流程端到端跑通；**真实模型，无伪造**。
- **回滚方案**：UI 功能开关回退，回退到既有界面与流程。

## 验收与里程碑

- **里程碑 M1（P1–P2 完成）**：Runtime 可替换架构成立，接口与事件协议收敛。
- **里程碑 M2（P3–P4 完成）**：持久化任务引擎 + 领域工具接入就绪。
- **里程碑 M3（P5–P6 完成）**：多 Agent 编排 + 模型策略与可观测性就绪。
- **里程碑 M4（P7–P8 完成）**：多 Agent 工作流 + 产品 UI + 发布验收完成。

**每里程碑必须**：真实测试通过 + 回滚预案验证 + 无现有能力回归，方可推进下一阶段。

> **全部阶段当前未实施，标 `NOT VERIFIED`。** 未实际验证的兼容性、性能与验收均不得声明为已完成。

# RESEARCH ORCHESTRATOR — 科研编排器设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`DURABLE_TASK_ENGINE.md`、`RUNTIME_ADAPTER_DESIGN.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标与定位

在 L3 建立**科研编排器**：把用户的自然语言科研目标，拆解为多 Agent 协作的、可持久化、可恢复、可审计的任务执行。

**核心原则**：**复用现有编排主体，强化而非重写**。现有 `HarnessOrchestrator`（自然语言→结构化计划）、
`AgentRegistry`（Agent 定义）、`DagScheduler` / `ResearchDirector`（DAG 并行调度）已是该编排器的实现主体。

**多 Agent 定位**：

- **Coordinator（研究协调者）**：负责目标解析、任务拆解、派发、聚合，**不直接产出科研结论**。
- **Literature Agent / Writing Agent / Review Agent**：三类领域 Agent，经 `AgentRuntime` 执行。
- **ClaimVerifier / DOI 核验 / PDF 提取 / Word 导出**：**保持确定性工具，不升级为 Agent**。

## 2. 现状基线（代码证据）

| 能力 | 现有实现 | 证据 |
| --- | --- | --- |
| 目标解析 | `HarnessOrchestrator.plan(goal)` → 结构化计划（项目名、方向、任务列表，含 `agent/outputs/dependsOn`） | `runtime/harness/orchestrator.py` |
| 领域 Agent 定义 | `AgentDefinition` + `AGENTS`（research-planner、literature-agent、research-gap-agent、methodology-agent、outline-agent、writing-agent、citation-agent、reviewer-agent、data-agent、formatting-agent） | `runtime/harness/agent_registry.py` |
| Agent 注册 | `AgentRegistry.register()` / `get_registry()` | `runtime/harness/agent_registry.py` |
| DAG 调度 | `DagScheduler`：依赖满足的节点**并发**执行，每节点独立 task/run/event，失败按 retry policy 重试，下游级联取消 | `runtime/harness/dag_scheduler.py` |
| 并发模型 | 进程内 `threading`，`RLock` 保护调度状态，`start_run` 起守护线程 | `runtime/harness/dag_scheduler.py:129-134` |
| 导演 | `ResearchDirector.plan_dag()` / `direct()`：目标 → DAG → 执行 → 聚合 | `runtime/harness/dag_scheduler.py:840` |
| 执行器 | `AgentRunner.start()` 驱动真实模型 + 真实工具 | `runtime/harness/agent_runner.py` |
| 审批门 | `approvals` 表 + `workflow_approvals` | `runtime/sidecar/store.py` |
| 端到端工作流 | `research_workflow.py`：plan→literature→verify→pdf→evidence→methodology→claim_verify→review→(approval)→quality→draft，逐阶段持久化可续跑 | `runtime/thesis/research_workflow.py` |

## 3. 目标编排结构

```text
用户自然语言目标
        │
        ▼
┌───────────────────────────────────────────┐
│ Research Coordinator（编排器，非领域产出）│
│  · 目标解析（复用 HarnessOrchestrator.plan）│
│  · 任务拆解 + 依赖图（复用 DagScheduler）  │
│  · 派发 / 聚合 / 质量门禁 / 审批          │
└───────────────────────────────────────────┘
        │ 派发到 AgentRuntime
        ▼
  ┌───────────┐  ┌───────────┐  ┌───────────┐
  │ Literature│  │  Writing  │  │  Review   │
  │   Agent    │  │   Agent   │  │   Agent   │
  │(文献检索)  │  │ (论文写作) │  │ (评审)    │
  └─────┬─────┘  └─────┬─────┘  └─────┬─────┘
        └────────── 领域工具（确定性，非 Agent）──────────┘
             ClaimVerifier · DOI 核验 · PDF 提取 · 证据图 · Word/PDF 导出
```

## 4. 多 Agent 六要素落点

| 要素 | 设计 | 落点 |
| --- | --- | --- |
| 任务划分 | Coordinator 解析目标生成任务 DAG，每任务绑定一个 Agent | 复用 `HarnessOrchestrator.plan` + `DagNode` |
| 上下文隔离 | 每 Agent 独立 `task_id`/`run_id`/事件流/工作区，不共享中间态 | 复用 `DagScheduler` 节点隔离 + `workspace_policy.py` |
| 交接（handoff） | 上游产物作为下游输入，经 `artifacts` 表引用，不复制内容 | 复用 `artifacts` + `workflow_steps.output_path` |
| 依赖 | `DagNode.depends_on`，依赖未满足不调度 | 复用 `dag_nodes` 依赖边 |
| 追踪 | `trace_id` 贯通任务/DAG/事件，经 `llm_call_log` 落库 | 复用 `llm_call_log(trace_id, dag_id, task_id, agent_name)` |
| 并发 | **默认 2–3，可配置**，上限保护，避免模型配额冲击 | 新增并发闸门（见 §5），复用线程调度 |

## 5. 并发治理（新增重点）

现有调度为进程内线程、依赖满足即并发，**无全局并发上限**。V2 需新增**并发闸门**：

- **全局默认并发 2–3**，按 `project_id` / 全局两级可配置。
- 上限取 `min(配置上限, 模型供应商配额)`，防止重试风暴击穿配额。
- 闸门与 `DagScheduler` 集成：节点进入 `READY` 后先取许可，无许可则回 `WAITING_DEPENDENCY`（语义复用）。
- 与 `runtime/research/budget.py` 预算闸门联动：预算不足时降低并发而非直接失败。

> 并发治理为**新增能力**，现有 `P1_CONCURRENCY_GOVERNANCE_REPORT.md` / `P8_CONCURRENCY_SCHEDULING_REPORT.md`
> 已做相关验证，本设计在其基础上收敛为统一闸门。**当前实现标 `NOT VERIFIED`。**

## 6. 领域工具边界（关键约束）

以下**保持确定性工具，不升级为 Agent**，由 Agent 在工具循环中调用：

| 工具 | 现有实现 | 证据 |
| --- | --- | --- |
| ClaimVerifier | `claim_verifier.py`（证据绑定的论点核验） | `runtime/thesis/claim_verifier.py` |
| 证据图 | `evidence_graph.py` `EvidenceGraphService` | `runtime/thesis/evidence_graph.py` |
| DOI/文献核验 | `literature_verify.py` | `runtime/thesis/literature_verify.py` |
| PDF 提取 | `pdf_extractor.py` | `runtime/thesis/pdf_extractor.py` |
| 评审 | `review_engine.py` `ReviewEngine`（确定性，模型规划路径显式 BLOCKED，不伪造） | `runtime/thesis/review_engine.py` |
| 质量评价 | `quality_evaluator.py` `QualityEvaluator`（确定性，无模型调用） | `runtime/thesis/quality_evaluator.py` |
| Word 导出 | `docx.py` | `runtime/thesis/docx.py` |

**理由**：这些能力**确定性、可复现、证据绑定**，升级为 Agent 会引入非确定性与幻觉风险，违背"不伪造、可审计"原则。

## 7. 与 Runtime / 任务引擎的边界

- Coordinator 通过 `AgentRuntime` 接口派发任务，**不直接驱动模型**。
- 任务状态由 `DURABLE_TASK_ENGINE` 权威持久化，Coordinator 只读 + 决策。
- 领域工具通过 Runtime 的工具授权（`TaskSpec.tool_grants`）暴露给 Agent，**不绕过权限边界**。

## 8. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 拆解正确性 | 目标 → DAG 的任务/依赖/Agent 绑定 | 依赖拓扑合法，无环 |
| 隔离测试 | 并发 Agent 中间态不串扰 | 无跨任务污染 |
| 交接测试 | 上游产物正确传递下游 | 引用一致，无复制漂移 |
| 并发闸门测试 | 默认 2–3，上限生效 | 不超过上限，配额不击穿 |
| 失败传播测试 | 节点失败 → 下游级联取消 | 无悬挂、无假成功 |
| 审批门测试 | 审批未过不进入下一阶段 | 门禁生效 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 9. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 编排器与 Runtime 紧耦合 | 无法替换 Harness | 仅经 `AgentRuntime` 接口派发 |
| 并发上限不当 | 配额击穿或浪费 | 默认 2–3 + 配额联动 + 预算闸门 |
| 领域工具被误升级为 Agent | 非确定性、幻觉 | 明确工具边界，评审拦截 |
| 聚合环节引入模型 | 结论不可复现 | 聚合以证据引用为准，不引入模型主观判断 |

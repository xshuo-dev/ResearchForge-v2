# RC7 — Research Workflow Automation 设计文档

- **阶段**：RC7（端到端科研任务自动化）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph、RC6.2 Literature Verification、RC6.3 PDF Extraction、RC6.4 Claim Verification、RC6.5 Multi-Agent Review、RC6.6 Quality Evaluation

## 0. 工作区保护

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变） |
| 分支 | `fix/thesis-workspace-delivery-rc1`（未变） |
| v11–v16 迁移 | 保留，本阶段新增 v17（纯增量） |
| 动作 | 无 reset/clean/强制回滚；未创建 commit |

## 1. P1 审计（现有工作流能力）

| 模块 | 现状 | RC7 复用 |
|---|---|---|
| `runtime/research/workflow.py` | LangGraph 分阶段工作流（plan→retrieve→experiment→verify→review→write），checkpoint 持久化 | 阶段状态模型参考；RC7 用独立编排器串联 RC6.x |
| `runtime/research/runner.py` | `start_workflow`/`resume_workflow`，每运行一个 checkpoint 库 | 断点恢复思路 |
| `runtime/harness/dag_scheduler.py` | 真实 DAG 调度、节点状态、并行、取消传播、严格输出校验 | DAG 语义与节点状态复用 |
| `runtime/research/budget.py` | 资源预算 | 预算约束可选 |
| RC6.1–RC6.6 | 证据图、文献核验、PDF 解析、论点验证、多 Agent 审稿、质量评价 | 各阶段真实执行器 |

**设计决策**：RC7 构建一个**端到端科研流水线编排器**，把 RC6.x 的能力串成一条真实执行的 DAG。每个阶段是真实执行器，产出真实产物（文件 / 图数据），状态持久化，支持断点恢复、用户审批、失败恢复、进度查询。**不得将静态流程或预制内容冒充真实自动化。**

## 2. 工作流阶段 DAG

```
plan → literature → verify → pdf → evidence → methodology → claim_verify → review → quality → draft
```

| 阶段 | 真实执行器 | 产物 | 依赖模型 |
|---|---|---|---|
| plan | 解析用户主题 → 结构化研究计划 | research_plan.json | 否（确定性） |
| literature | 真实 Crossref/OpenAlex 检索 | literature.json | 否（真实外部 API） |
| verify | RC6.2 文献真实性核验 | 源核验状态入图 | 否 |
| pdf | RC6.3 PDF 解析 + 证据提取 | 证据入图 | 否 |
| evidence | RC6.1 Evidence Graph | 图数据 | 否 |
| methodology | 从证据图/文献设计研究方法 | methodology.json | 否（确定性） |
| claim_verify | RC6.4 论点验证 | claim_verifications | 否 |
| review | RC6.5 多 Agent 审稿 | review_runs/findings | 否 |
| quality | RC6.6 质量评价 | quality_runs/scores | 否 |
| draft | 从论点+证据+审稿组织论文初稿 | draft.md | **是（完整生成）** |

**`draft` 阶段处理**：完整、润色的论文初稿需要真实模型。当前模型路径 BLOCKED，因此 `draft` 阶段用**确定性组装**——从已验证的论点、证据引用、审稿结果组织出结构化初稿（真实引用真实证据），并明确标注这是确定性组装，完整语言生成需模型（BLOCKED）。不伪造完整初稿。

## 3. 编排器职责

- **DAG 自动规划**：固定阶段模板 + 依赖解析，校验无环。
- **任务依赖**：阶段按依赖顺序执行，前置完成后才运行。
- **断点恢复**：从持久化的阶段状态恢复，已完成的阶段不重跑。
- **任务进度**：实时查询每阶段状态。
- **Agent 失败恢复**：阶段失败可重试（指数退避），超过次数标记 failed。
- **用户审批**：`review` 之后、`draft` 之前设审批节点，等待用户决策（approve/reject）。
- **项目文件管理**：每阶段产物写入项目工作区。
- **真实执行状态**：每阶段真实执行，状态持久化。

## 4. 持久化（v17 迁移，纯增量）

- `workflow_runs`：一次工作流运行（run_id, project_id, topic, state, current_stage, created_at, finished_at）。
- `workflow_steps`：每阶段状态（run_id, project_id, stage, state, attempts, output_path, error, started_at, finished_at）。
- `workflow_approvals`：审批记录（approval_id, run_id, project_id, stage, decision, decided_by, created_at）。

历史追加；断点恢复读取 `workflow_steps`。

## 5. 执行模型

- 编排器按阶段依赖顺序**串行执行**（科研流水线各阶段有强数据依赖，非独立并行）。
- 每阶段执行器是真实调用：确定性阶段调用 RC6.x 服务；文献检索调用真实 Crossref。
- 阶段产物落盘 + 状态入库，失败可从上一完成阶段恢复。
- 审批节点：编排器在 `review` 后暂停，等待 `approve` 才进入 `draft`；`reject` 则停止并记录。

## 6. 验收要点

- 真实执行：从主题到产物，每阶段真实运行、状态持久化。
- 断点恢复：中断后从断点继续，不重跑已完成阶段。
- 审批：review 后需审批才能 draft。
- 失败恢复：阶段失败可重试，不伪造成功。
- 进度：真实进度可查。
- 确定性阶段全部真实执行；draft 完整生成如实标记需模型。

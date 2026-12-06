# RC6.5 — Multi-Agent Academic Review 设计文档

- **阶段**：RC6.5（多 Agent 学术交叉审稿）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.1 Evidence Graph、RC6.2 Literature Verification、RC6.3 PDF Extraction、RC6.4 Claim Verification

## 0. 工作区保护

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变） |
| 分支 | `fix/thesis-workspace-delivery-rc1`（未变） |
| v11–v14 迁移 | 保留，本阶段新增 v15（纯增量） |
| 动作 | 无 reset/clean/强制回滚；未创建 commit |

## 1. P1 审计结论（现有多 Agent 能力）

| 模块 | 现状 | RC6.5 复用方式 |
|---|---|---|
| `runtime/harness/dag_scheduler.py` | 真实 DAG 调度器：节点状态机、并行执行、取消传播、严格输出校验 | 复用其 DAG 语义与节点状态；审稿 DAG 用轻量编排（见 §3） |
| `runtime/harness/agent_registry.py` | 10 个真实 agent 定义，含 `reviewer-agent` | 复用 AgentDefinition 结构；新增 4 个审稿角色定义 |
| `runtime/harness/orchestrator.py` | 模型驱动规划（真实模型调用） | 模型规划路径保留但**标记 BLOCKED**（与 RC6.4 一致，凭据/端点不匹配），不伪造 |
| `runtime/thesis/evidence_graph.py` | Claim/Evidence/Source/Locator/Verification 查询 | 审稿器直接读取真实图数据作为审查依据 |
| `runtime/thesis/claim_verifier.py` | 确定性 claim↔evidence 判定 | 证据审稿器复用其判定结果作为证据支持依据 |
| `runtime/thesis/review.py` | 导师评语/版本 diff/完整性标记 | 不重叠（不同关注点），本阶段新增独立审稿引擎 |

**关键判断**：RC6.5 的审稿必须**保留原始证据和来源**，且**不能以简单多数投票决定学术事实**。因此审稿器的判定必须建立在**真实证据图数据**上（确定性、可溯源、可离线测试），而非让模型自由发挥。模型驱动的规划/生成路径单独保留并明确标记为环境受限。

## 2. 审稿角色

| 角色 | 审查焦点 | 数据来源 |
|---|---|---|
| Review Orchestrator | 编排审稿 DAG、聚合各审稿器、冲突检测、严重度分级、生成最终报告 | 其他审稿器产出 |
| Literature Reviewer | 文献质量、引用完整性、DOI 核验状态、来源可信度 | `Source.doi_verification`、`Citation`、证据图 |
| Evidence Reviewer | 证据覆盖率、定位完整性、证据真实性、claim 支持链 | `Claim`/`Evidence`/`Locator`/RC6.4 判定 |
| Methodology Reviewer | 论点类型合理性、因果/范围断言、论证逻辑一致性 | Claim 文本 + 证据支持判定 |
| Data Reviewer | 数值/统计结论一致性、数据与结论一致性 | Claim/Evidence 中的数值比对 |

## 3. 工作流

```
review_request(project_id, paper_ref)
  → build_review_dag()          # 审稿 DAG：4 个专业审稿器并行
  → run reviewers (parallel, deterministic, evidence-backed)
       Literature Reviewer   ┐
       Evidence Reviewer     ├ 每个审稿器产出结构化 findings（含证据引用）
       Methodology Reviewer  │ 严重度分级，绑定真实 claim/evidence/source
       Data Reviewer         ┘
  → detect_conflicts()          # 交叉冲突检测（不投票，标为待人工裁决）
  → aggregate()                 # 生成最终审稿报告（维度汇总 + 冲突 + 证据引用）
  → persist (review_runs / review_findings / review_conflicts)
```

**审稿 DAG**：4 个专业审稿器**独立并行**执行，互不依赖，最后由 Orchestrator 聚合。这符合"专业 Agent 独立审查 + 并行执行"。

## 4. 严重度分级

- `critical`：证据缺失但论点断言强、或数值/方向硬冲突、或来源未核验却被引用
- `major`：部分证据支持、因果误判风险、定位缺失、引用不完整
- `minor`：覆盖充分但有措辞/范围可改进
- `info`：提示性建议，不涉及证据链

分级依据写入 finding，可溯源到具体 claim/evidence。

## 5. 冲突检测（不投票）

当两个审稿器对**同一 claim/evidence** 给出**互斥**结论（例如 Evidence Reviewer 判 SUPPORTS、Methodology Reviewer 判因果不成立），记为 `conflict`，状态为 `open`，**不通过多数投票裁决**，需人工确认。冲突保留双方原文与证据引用。

## 6. 持久化（v15 迁移，纯增量）

- `review_runs`：审稿运行（run_id, project_id, paper_ref, state, counts, created_at）
- `review_findings`：单条审稿意见（finding_id, run_id, reviewer, claim_id, evidence_id, source_id, severity, category, message, evidence_ref, created_at）
- `review_conflicts`：冲突记录（conflict_id, run_id, claim_id, reviewers, description, state, created_at）

保留历史：每次审稿是一次新的 `review_runs`，finding/conflict 追加，不覆盖。

## 7. 验收要点

- 审稿意见保留原始证据引用（claim/evidence/source ID + 原文引用）。
- 并行执行、冲突检测、严重度分级真实落库。
- 不以多数投票决定学术事实。
- 模型规划路径明确 BLOCKED，不伪造。

# RC8 — Intelligent Paper Revision 设计文档

- **阶段**：RC8（根据审稿结果自动修订论文）
- **日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变）
- **依赖**：RC6.4 Claim Verification、RC6.5 Multi-Agent Review、RC6.6 Quality、RC7 Workflow（论文产物）

## 0. 工作区保护

| 检查项 | 结果 |
|---|---|
| `git rev-parse HEAD` | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（未变） |
| 分支 | `fix/thesis-workspace-delivery-rc1`（未变） |
| v11–v17 迁移 | 保留，本阶段新增 v18（纯增量） |
| 动作 | 无 reset/clean/强制回滚；未创建 commit |

## 1. P1 审计（可用能力）

| 模块 | 现状 | RC8 复用 |
|---|---|---|
| `review_engine.py`（RC6.5） | `review_findings`（reviewer/category/severity/message/claim_id/evidence_id/source_id/evidence_ref） | 修改需求来源：把 finding 映射到论文位置 |
| `research_workflow.py`（RC7） | draft 产物（draft.md） | 待修订的论文内容 |
| `review.py` | SupervisoryComment、版本 diff、完整性标记 | 版本历史与 diff 思路 |
| `claim_verifier.py`（RC6.4） | Claim 验证 | 修改后重新验证 |
| `quality_evaluator.py`（RC6.6） | 质量评价 | 修改后重新评价 |
| `evidence_graph.py` | Claim/Evidence/Source/Locator | 修订不得破坏引用/证据链 |

## 2. 目标与约束

**目标**：根据审稿结果自动修订论文：审稿问题 → 论文位置映射 → 修改计划 → 修改段落 → 保留原文版本 → 前后对比 → 检查引用/证据仍成立 → 重新 Claim Verification → 重新质量评价。

**硬约束**：
- 不得擅自修改没有问题的内容。
- 保留修改历史（原文版本不可丢失）。
- 修改后必须重新验证（claim verification + quality）。
- 不得编造引用或证据。

## 3. 修订模型（确定性、受控）

修订是**确定性编辑**，非模型自由改写。每个 finding 映射到一个明确的修订动作，作用于定位到的原文：

| finding category | 修订动作 | 安全性 |
|---|---|---|
| `assertion_not_established` | 在对应段落添加限定语/证据引用标注，弱化过强断言 | 只改措辞与引用，不改数据 |
| `evidence_missing` | 标注该论点证据缺失，保留论点但不声称已支持 | 不补造证据 |
| `numeric_inconsistency` | 标记数值冲突，要求人工核对（不自动改数值） | 不改数值 |
| `source_unverified` | 标注来源待核验，保留引用 | 不删真实引用 |
| `locator_missing` | 标注定位缺失 | 不伪造页码 |

**修订动作类型**：`annotate`（添加标注）、`clarify`（限定措辞）、`flag`（标记待处理）。**无 `rewrite_data`/`fabricate` 动作**——数据/数值/证据缺失一律只标注，交人工，不自动篡改。

## 4. 工作流

```
revise(project_id, run_id)
  → load review findings (RC6.5) + draft (RC7)
  → map findings to paper sections (by claim text / evidence ref)
  → build revision plan (per-finding: action, target section, before text, after text)
  → apply revisions (deterministic, anchored to real text)
  → save new version (preserve original)
  → compute before/after diff
  → re-verify claims (RC6.4) + re-evaluate quality (RC6.6)
  → persist revision_runs + revision_actions + revision_versions
```

**映射**：finding 通过 `claim_id` 关联到论文中对应的论点段落；通过 `evidence_ref` 定位证据。映射不到时记为 `unmapped`，不强行修改。

**版本保留**：每次修订产生一个新版本，保留上一版原文，`revision_versions` 记录版本链（version_id, run_id, content_sha256, parent_version_id, created_at）。

## 5. 重新验证

修订后必须重新执行：
- **Claim Verification（RC6.4）**：对受影响 claim 重新 `verify`，记录新判定（追加式，不覆盖旧判定）。
- **Quality Evaluation（RC6.6）**：重新 `evaluate`，记录新质量运行（追加式）。

修订前后的验证/质量结果都保留，可对比。

## 6. 持久化（v18 迁移，纯增量）

- `revision_runs`：一次修订运行（run_id, project_id, review_run_id, state, version_count, created_at, finished_at）。
- `revision_actions`：每个修订动作（action_id, run_id, project_id, finding_id, claim_id, category, action_type, target_section, before_text, after_text, created_at）。
- `revision_versions`：论文版本链（version_id, run_id, project_id, content_sha256, parent_version_id, created_at）。

历史追加，不覆盖；原文版本完整保留。

## 7. 验收要点

- 只针对有 finding 的问题内容修订，无问题内容不动。
- 原文版本保留，前后 diff 可查。
- 修改后重新 claim 验证 + 质量评价，结果可追溯。
- 数据/数值/证据缺失只标注，不篡改、不编造。
- 确定性编辑可离线测试。

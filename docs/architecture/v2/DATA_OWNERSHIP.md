# DATA OWNERSHIP — 数据归属与知识库设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`DURABLE_TASK_ENGINE.md`、`SECURITY_ARCHITECTURE.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标

明确 **ResearchForge（RF）** 与 **DSH Runtime** 之间的**数据归属边界**，避免职责重叠、数据漂移与越权访问，
并设计科研知识库的归属、检索与隔离机制。

**核心原则**：**RF 拥有科研业务数据，DSH 拥有运行时状态**；RF 只存必要的 ID 与映射，**不复制 DSH 内部数据**。

## 2. 数据归属边界

### 2.1 ResearchForge 拥有（权威源，RF 直写）

| 数据 | 承载表/存储 | 证据 |
| --- | --- | --- |
| 项目 | `projects`（project_id/name/root/archived） | `runtime/sidecar/store.py` |
| 任务与运行 | `tasks` / `runs` / `events` | `runtime/sidecar/store.py` |
| 论文项目 | `thesis_projects` / `thesis_chapters` / `thesis_documents` | `runtime/sidecar/store.py` |
| 文献与证据 | `evidence_*`（claims/sources/segments/locators/citations/verifications） | `runtime/sidecar/store.py` |
| 论点核验 | `claim_verifications` | `runtime/sidecar/store.py` |
| 评审 | `review_runs` / `review_findings` / `review_conflicts` | `runtime/sidecar/store.py` |
| 质量评测 | `quality_runs` / `quality_scores` | `runtime/sidecar/store.py` |
| 产物 | `artifacts`（project_id/task_id/rel_path/sha256） | `runtime/sidecar/store.py` |
| 审批 | `approvals` / `workflow_approvals` | `runtime/sidecar/store.py` |
| 会话 | `conversations` / `conversation_messages` | `runtime/sidecar/store.py` |
| 模型调用记录 | `llm_call_log` | `runtime/sidecar/store.py` |
| 预算与定价 | `budget_ledger` / `budget_state` / `model_pricing` | `runtime/sidecar/store.py` |
| 扩展/插件登记 | `extensions`（kind/name/version/hash/state/licence） | `runtime/sidecar/store.py` |

**判定**：上述均为**科研业务数据**，是产品的权威源，**DSH 不直写、不持有**。

### 2.2 DSH Runtime 拥有（运行时状态，DSH 管理）

| 数据 | 说明 |
| --- | --- |
| Runtime 会话（session） | 执行会话、消息流、内部缓冲 |
| 执行状态 | Runtime 侧的步骤、工具调用中间态、checkpoint 原始数据 |
| 工具执行记录 | Runtime 发起的工具调用流水 |
| 沙箱/工作区临时态 | 执行过程中的临时文件、进程状态 |

**边界**：这些是**执行态**数据，生命周期与任务执行绑定，**任务结束后可归档**，无需永久保存。

### 2.3 RF 侧只存"引用与映射"

RF 在 `tasks` 表（V2 扩展字段）中**仅保存**：

- `runtime_id`：使用哪个 Runtime。
- `runtime_session_id`：该任务对应的 DSH 会话标识（**引用，非复制**）。

**不复制** DSH 的会话内容、工具中间态。需要时经 `AgentRuntime` 接口按 `runtime_session_id` **回查**。

## 3. 交互规则

1. **RF → DSH**：RF 通过 `TaskSpec` 下发任务，携带必要上下文与工具授权，**不传递整库数据**。
2. **DSH → RF**：DSH 只回传**结构化结果与产物引用**（`TaskResult.artifacts`），不回传内部会话。
3. **状态权威**：任务/科研数据状态以 RF 为准；DSH 的执行态仅作执行期参考。
4. **禁止越权**：DSH 不得直接写 RF 生产库；RF 不得改写 DSH 内部执行态。

## 4. 知识库设计

科研知识库是 **RF 拥有的领域能力**，承载文献、证据与论文知识，服务于科研 Agent。

### 4.1 归属与层级

| 层级 | 范围 | 说明 |
| --- | --- | --- |
| 项目级 | 单项目内文献、证据、论文 | 默认隔离，项目间不共享 |
| 用户级 | 用户个人文献库、偏好 | 跨项目可选复用 |

**权限隔离**：项目级数据**默认不跨项目访问**；用户级数据需显式授权。

### 4.2 能力要求落点

| 要求 | 设计 | 复用基础 |
| --- | --- | --- |
| 去重 | 按 DOI/标题规范化去重 | 复用 `evidence_sources` DOI 唯一索引（`idx_evidence_sources_doi`） |
| 版本化 | 文献/证据/论文**版本留痕**，不覆盖 | 复用 `quality_runs` append-only + `artifacts` 历史 |
| 原始位置 | 记录文献原始出处（DOI/URL/来源） | 复用 `evidence_locators`、`evidence_sources` |
| 关键词检索 | 基于元数据的关键词搜索 | 复用 `evidence_*` 索引 |
| 向量检索 | 语义检索（文献/证据向量化） | **新增**（向量索引层，不替代结构化检索） |
| 权限隔离 | 项目/用户级权限校验 | **新增**（访问控制，见安全架构） |

### 4.3 检索策略

- **结构化检索优先**：DOI、标题、作者、来源等确定性字段走结构化查询，**可复现**。
- **向量检索辅助**：语义相似度用于召回，**结果必须回链到原始证据**，不生成无出处内容。
- **混合检索**：结构化 + 向量融合，**去重后**返回，每条结果带**原始位置**与**证据引用**。

## 5. 数据生命周期

| 数据 | 生命周期 |
| --- | --- |
| 任务/运行/事件 | 随项目保留，可归档 |
| 证据/文献 | 长期保留，版本化，去重 |
| 论文产物 | 版本留痕，交付后归档 |
| DSH 执行态 | 任务结束归档/清理，**不永久占用** |
| 日志 | 按保留策略归档，**不含敏感信息** |

## 6. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 归属边界测试 | RF 不写 DSH 态、DSH 不写 RF 库 | 越权写入被拒 |
| 引用完整性测试 | 仅存 ID，可回查 | 引用可达，无复制漂移 |
| 权限隔离测试 | 项目级/用户级访问控制 | 无越权访问 |
| 去重测试 | 同 DOI/标题去重 | 无重复入库 |
| 版本化测试 | 历史不覆盖 | 版本留痕完整 |
| 检索回链测试 | 向量结果带原始出处 | 无无出处内容 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 7. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 职责重叠导致双写 | 数据漂移 | 明确权威源，单一写入口 |
| RF 复制 DSH 内部态 | 冗余与泄露 | 仅存 ID，按需回查 |
| 知识库权限缺失 | 越权访问 | 项目/用户级隔离 + 访问控制 |
| 向量检索无出处 | 幻觉引用 | 强制回链原始证据 |

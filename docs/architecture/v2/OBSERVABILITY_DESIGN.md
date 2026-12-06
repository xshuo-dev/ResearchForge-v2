# OBSERVABILITY — 可观测性设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`MODEL_GATEWAY_DESIGN.md`、`DURABLE_TASK_ENGINE.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标

建立**三层贯通、无伪造、无敏感信息**的可观测性体系，覆盖任务、模型、预算与执行全链路。

**核心原则**：**只记真实数据，不伪造 token/成本**；**日志不含密钥、隐私、论文正文**。

## 2. 现状基线（代码证据）

| 能力 | 现有实现 | 证据 |
| --- | --- | --- |
| 调用日志 | `llm_call_log`：request_id/trace_id/dag_id/task_id/agent_name/provider/model/input_tokens/output_tokens/cached_tokens/estimated_cost/actual_cost/latency_ms/http_status/retry_count/status/reason | `runtime/sidecar/store.py` |
| 审计日志 | `audit` 表（at/action/detail） | `runtime/sidecar/store.py` |
| 任务事件流 | `events`（task_id/run_id/seq/at/type/payload） | `runtime/sidecar/store.py` |
| 预算记账 | `budget_ledger`（at/day/scope/task_id/ref_id/action/amount_cny）+ `budget_state` | `runtime/sidecar/store.py` |
| 定价 | `model_pricing`（model/input_price_per_1k/output_price_per_1k/cache_price_per_1k/currency/source/updated_at） | `runtime/sidecar/store.py` |
| 密钥脱敏 | `ProviderConfig.describe()` 仅返回脱敏视图 | `runtime/llm_provider.py` |

## 3. 三层追踪模型

**同一次模型调用**由同一 `request_id` + `trace_id` 贯通三层，缺一层即视为追踪不完整：

| 层 | 名称 | 归属 | 记录内容 |
| --- | --- | --- | --- |
| **L1** | RF 请求日志 | ResearchForge | 用户请求、任务、Agent、产物引用、审批 |
| **L2** | DSH 执行日志 | Runtime | 会话、工具调用、事件序列、checkpoint |
| **L3** | 供应商实际调用记录 | 模型供应商 | 真实 token、延迟、HTTP 状态、实际成本 |

**贯通规则**：`request_id` 由 Model Gateway 生成，`trace_id` 由编排器在任务创建时生成并下传，
三层共享同一标识，`llm_call_log` 为汇聚点。

## 4. 必记录字段（对齐任务要求）

| 字段 | 来源 | 说明 |
| --- | --- | --- |
| `provider` / `model` | 网关 | 模型与供应商 |
| `request_id` | 网关 | 单次调用唯一标识 |
| `task_id` | 任务引擎 | 任务归属 |
| `agent_id` | 编排器 | Agent 归属（`llm_call_log.agent_name`） |
| `tokens`（input/output/cached） | 供应商返回 | **真实计数，不估算伪造** |
| `latency_ms` | 网关计时 | 真实延迟 |
| `success_rate` | 聚合计算 | 按 provider/model/task 聚合 |
| `failure_reason` | 网关 | 失败原因（`llm_call_log.reason`） |
| `retry_count` | 网关/调度 | 重试次数 |
| `cache_hits` | 网关 | 缓存命中（`cached_tokens`） |
| `per_task_cost` / `per_project_cost` | 预算聚合 | 由 `budget_ledger` 汇总 |

## 5. 成本与预算一致性

- **估算成本**（`estimated_cost`）：调用前按 `model_pricing` + token 预估。
- **实际成本**（`actual_cost`）：供应商返回后按真实用量核算。
- **预算记账**（`budget_ledger`）：以实际成本为准，`amount_cny` 统一币种折算。
- **一致性校验**：估算与实际偏差超阈值时告警，**不静默修正**，避免伪造成本。

**禁止**：不得用估算成本冒充实际成本，不得虚构 token 数。`GuardedLLM` 的 `_pre_estimate`/`_post_estimate`
（`runtime/costguard/guarded_llm.py`）是现有预估/核算落点，本设计在其上对齐。

## 6. 敏感信息红线

| 禁止入日志 | 理由 |
| --- | --- |
| API Key / 密钥 | 安全泄露 |
| 用户隐私、对话明文 | 隐私合规 |
| 论文正文 / 文献原文 | 版权与隐私，且无审计价值 |

日志仅记录**元数据与统计**。需要上下文时记录**引用 ID**（task_id/artifact_id/source_id），**不复制内容**。

## 7. 采集与展示

| 维度 | 展示 |
| --- | --- |
| 任务级 | 单任务事件流、状态、产物、成本 |
| 项目级 | 项目聚合成本、模型用量、成功/失败率 |
| 全局 | provider/model 健康、预算消耗、异常告警 |

**前端**（L5 产品层）提供"任务进度与执行日志"、"调用监控"，数据源自上述表，**只读**。

## 8. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 三层贯通测试 | 同 request_id 三层可达 | 无断链 |
| 字段完整性测试 | 必记录字段齐全 | 无缺失 |
| 成本一致性测试 | 估算 vs 实际偏差 | 超阈告警，不伪造 |
| 敏感信息测试 | 日志无 key/正文 | 零泄露 |
| 聚合测试 | per-task/project 成本准确 | 与 ledger 一致 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 9. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| token/成本伪造 | 预算失真 | 强制真实计数，偏差告警 |
| 日志泄露敏感信息 | 安全/合规事故 | 红线校验 + 脱敏复用 |
| 三层追踪断链 | 无法定位问题 | request_id/trace_id 强贯通 |
| 日志膨胀 | 性能与存储压力 | 按项目/任务分区，定期归档 |

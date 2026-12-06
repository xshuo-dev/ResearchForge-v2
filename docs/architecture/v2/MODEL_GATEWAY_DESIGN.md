# MODEL GATEWAY — 模型网关设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`RESEARCH_ORCHESTRATOR.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标

在 L2 与 L1 之间建立**统一模型网关**：所有模型调用经同一入口，承载多供应商、路由、限额、预算、
统计、追踪与降级，**消除多条直连调用路径**。

**核心原则**：**复用现有适配与计费能力，收敛调用入口**，不新增模型客户端，不切换当前模型配置。

## 2. 现状基线（代码证据）

| 能力 | 现有实现 | 证据 |
| --- | --- | --- |
| 供应商解析 | `resolve_provider()`：env 优先（`DEEPSEEK_API_KEY`），`~/.dsh/.credentials.yaml` 兜底 | `runtime/llm_provider.py` |
| 模型映射 | `litellm_model(config)`；默认 `deepseek-flash` / `https://api.deepseek.com` | `runtime/llm_provider.py` |
| 密钥安全 | `ProviderConfig.describe()` 返回**脱敏**视图（keySource/keyPresent/keyLength/keyPrefix），不落明文 | `runtime/llm_provider.py` |
| 直连调用路径 1 | `runtime/thesis/writing.py:105-109` `_litellm_complete` → `litellm.completion(...)` | `runtime/thesis/writing.py` |
| 直连调用路径 2 | `runtime/harness/orchestrator.py:120-124` `_litellm_complete` → `litellm.completion(...)` | `runtime/harness/orchestrator.py` |
| 模型防护 | `GuardedLLM`（`runtime/costguard/guarded_llm.py`）：成本预估、资源预检、guarded 调用，包裹 OpenHands LLM | `runtime/costguard/guarded_llm.py` |
| 预算 | `runtime/research/budget.py` + `runtime/costguard/budget.py`（ledger + state） | `runtime/research/budget.py`、`runtime/costguard/budget.py` |
| 定价 | `runtime/harness/pricing.py` + `runtime/costguard/pricing.py` + `model_pricing` 表 | `runtime/harness/pricing.py` |
| 调用日志 | `llm_call_log`（request_id/trace_id/dag_id/task_id/agent_name/provider/model/tokens/cost/latency/status/reason/retry_count） | `runtime/sidecar/store.py` |

**关键问题**：存在**两条独立的 LiteLLM 直连路径**（`writing.py` 与 `orchestrator.py`），
二者各自构造 `litellm.completion`，**未经过统一入口**，导致限额、追踪、降级策略分散。

## 3. 目标结构

```text
所有调用方（Writing / Orchestrator / AgentRunner / 未来 DSH 适配）
        │ 唯一入口
        ▼
┌──────────────────────────────────────────────┐
│ ModelGateway（统一模型网关）                    │
│  · 模型元数据：provider / model_id / api_base / │
│    context_window / prices / tool_call /       │
│    structured_output / streaming / vision /    │
│    health                                       │
│  · 路由策略：project / agent / task 级配置     │
│  · 限额：rate_limit · timeout · retry          │
│  · 降级：failover / fallback                   │
│  · 预算：复用 budget 闸门                      │
│  · 统计：token / cost / 缓存命中               │
│  · 追踪：request_id / trace_id 三层贯通        │
└──────────────────────────────────────────────┘
        │ 受 GuardedLLM 防护
        ▼
   真实供应商（DeepSeek 默认，可配置）
```

## 4. 模型元数据契约

每个可用模型登记一条 `ModelProfile`，供路由与前端展示：

```python
@dataclass(frozen=True)
class ModelProfile:
    model_id: str            # 唯一标识，如 "deepseek-flash"
    provider: str            # deepseek | openai | ...
    api_base: str
    context_window: int
    input_price_per_1k: float | None
    output_price_per_1k: float | None
    cache_price_per_1k: float | None
    supports_tool_call: bool
    supports_structured_output: bool
    supports_streaming: bool
    supports_vision: bool
    health: str              # healthy | degraded | down
```

**数据源**：复用 `model_pricing` 表承载价格；元数据其余字段由配置/注册表提供，**不重复建表**。

## 5. 配置层级与优先级

模型选择按 **project > agent > task > 全局默认** 逐级解析，高优先级覆盖低优先级：

1. **task**：`TaskSpec.model_profile`（单任务指定）。
2. **agent**：`AgentDefinition.model_preference`（如 `deepseek-flash`）。
3. **project**：项目级模型配置。
4. **全局默认**：`resolve_provider()` 结果。

**关键约束**：**不得出现 RF 与 DSH 两套冲突的模型配置**。DSH 侧模型配置经网关**映射/托管**，
不另立并行配置源。当前默认模型保持不变（DeepSeek），**不擅自切换**。

## 6. 治理能力落点

| 能力 | 设计 | 复用/新增 |
| --- | --- | --- |
| 限额 | 每供应商并发 + 每分钟请求数，超限排队或拒绝 | 新增（收敛） |
| 超时/重试 | 统一超时 + 指数退避，与 `DagNode` retry policy 对齐 | 复用 retry + 新增统一策略 |
| 降级 | 主模型失败按健康度 failover 到备用模型，记录降级原因 | 新增 |
| 预算 | 调用前预检、调用后记账，复用 `budget_ledger`/`budget_state` | 复用 |
| 统计 | token / cost / 缓存命中，落 `llm_call_log` | 复用 |
| 追踪 | `request_id` + `trace_id` 贯通 RF 请求日志 / DSH 执行日志 / 供应商记录 | 复用 + 贯通 |
| 缓存 | 相同请求去重，命中记 `cached_tokens` | 新增（`llm_call_log` 已存该字段） |

## 7. 收敛两条直连路径

**迁移策略（不重写业务）**：

1. 在 `writing.py` 与 `orchestrator.py` 的 `_litellm_complete` 内部，改为**调用 `ModelGateway.complete()`**，
   保持方法签名与返回结构不变，**业务逻辑零改动**。
2. `GuardedLLM` 作为网关的**防护层**保留，OpenHands 侧仍经其包裹。
3. 收敛后**禁止新增任何 `litellm.completion` 直连**，统一走网关。
4. 保留现有默认模型，网关默认路由指向 `deepseek-flash`，**不改变线上行为**。

## 8. 安全与隐私

- 日志**不含 API Key**：沿用 `ProviderConfig.describe()` 脱敏，`llm_call_log` 不落 key。
- **不含隐私明文**：论文正文、对话内容不写入调用日志，仅记录元数据与统计。
- 密钥来源仅 env / 受管凭据文件，**不写盘、不进日志**（沿用 `runtime/llm_provider.py` 现有约束）。

## 9. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 入口收敛测试 | 两条直连路径改走网关后行为一致 | 输出等价，无回归 |
| 路由优先级测试 | task/agent/project/default 覆盖 | 优先级正确 |
| 限额测试 | 并发/速率超限 | 排队或拒绝，不击穿配额 |
| 降级测试 | 主模型失败 failover | 降级成功且记录原因 |
| 预算测试 | 超预算拦截/记账 | 预算准确，不超支 |
| 追踪测试 | request_id/trace_id 三层贯通 | 全链路可追溯 |
| 密钥安全测试 | 日志/落库无 key 明文 | 零泄漏 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 10. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 收敛改动影响现有写作/规划 | 论文生成回归 | 保持签名与返回不变，回归测试 |
| RF/DSH 模型配置冲突 | 路由错乱 | 网关单一配置源，禁止并行 |
| 降级引入非预期模型 | 输出风格变化 | 降级需可观测、可配置、默认关闭自动 failover |
| 网关成为单点 | 可用性下降 | 网关轻量无状态，故障可回退直连（保留兜底） |

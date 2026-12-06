# DeepSeek 额度消耗修复方案（DEEPSEEK_REMEDIATION_PLAN）

- 审计日期：2026-11-25
- 状态：**修复建议，未自动执行任何破坏性操作**
- 依据：`DEEPSEEK_USAGE_AUDIT.md`（结论 FAIL）、`DEEPSEEK_API_CALL_TRACE.md`、`DEEPSEEK_COST_ANALYSIS.md`

---

## 0. 处置原则

1. **先生成建议，不自动执行破坏性操作。** 涉及改代码、改配置、关进程的动作，全部标注为"待用户确认后执行"。
2. **不中断正在运行的重要科研任务。** 当前 `lit` 节点仍在跑，任何改动应在**任务结束后**或**新任务**上验证。
3. **不删除数据库、日志、配置。** 所有修复均为新增防护或新增字段，保留历史证据。
4. **不输出完整 Key/Token/密码。**

---

## 1. 紧急止血（可立即、非破坏性）

按风险从高到低，建议用户确认后执行：

| 动作 | 具体操作 | 风险 | 是否自动执行 |
|---|---|---|---|
| **停掉无人值守测试** | 结束验收测试及其 Sidecar 进程树（PID 20344/35700 → 38244/31660），或等待该 pytest 自行结束 | 低（属测试实例，非生产任务）；结束后 DAG 会标记为 interrupted | **否，需用户确认** |
| **撤销/轮换测试 Key** | 若测试所用 `sk-` Key 与生产共用，在 DeepSeek 控制台轮换，仅保留专用测试 Key | 低 | **否，需用户确认** |
| **核对账户来源** | 在 DeepSeek 后台按 Key/时间窗拉取今日用量明细，确认 ¥1.42 中本项目占比，并排除 `DeepSeek Harness.exe`（DSH 桌面端）等其他来源 | 无 | 建议用户执行 |

> 注意：本方案**不**包含关闭 Sidecar 或删除状态库的操作。如确需终止运行中任务，应由用户显式操作。

---

## 2. 九项防护机制建议（对应任务书要求）

### 2.1 无限重试限制

**现状**：`dag_scheduler.py` 的 `max_attempts` 默认 1，逻辑已正确（`attempts < max_attempts` 才重试，且失败即置终态）。**未发现无限重试。**

**建议**：
- 保留当前 `max_attempts=1` 默认值，**不**放宽。
- 增加**全局重试预算**：单个 DAG 运行中，所有节点的重试总次数设上限（如 ≤ 节点数 × 2），超过则整 DAG 置 `failed`，避免"每节点各重试一次"在大型 DAG 上累加放大。
- 为重试增加**退避上限**：`backoff_seconds` 设最大值（如 ≤ 60s），防止长退避叠加。

**改动位置**：`runtime/harness/dag_scheduler.py`（新增运行级重试计数）。

### 2.2 Agent 最大调用次数限制

**现状**：`maxIterations`（默认 8）是**每节点**的 Agent 循环上限，且**已生效**（`method` 节点因触顶 8 而失败）。但它只限轮数，**不限每轮上下文规模**。

**建议**：
- 保留 `maxIterations` 作为轮数硬上限。
- **新增每任务 LLM 调用次数上限**（如默认 30 次）：在 adapter 记录 `llm_calls`，超过即 `AgentTurnFailed` 并标记 `BudgetExceeded`，让 Agent 以确定状态停止，而非继续消耗。
- 将上限暴露为节点配置（`maxLlmCalls`），允许按节点设置。

**改动位置**：`runtime/adapters/openhands/adapter.py`（在 `run_prompt` 内做调用计数与拦截）、`runtime/harness/agent_runner.py`。

### 2.3 单任务 Token 预算

**现状**：`runtime/research/budget.py` 的 `ResourceBudget` **有** `max_tokens`（默认 200,000），但**未接入**实际调用路径（仅单元测试使用）。

**建议**：
- 将 `ResourceBudget` 接入 `AgentRunner.start()`：任务开始 `acquire()`，每次 `token.usage` 增量 `charge()`，超限即中止该任务。
- 默认单任务 `max_tokens` 建议设为 **200,000–500,000**（按业务规模），并在节点级可配。
- 超限时写入明确的 `BudgetExceeded` 终态与 `task.failed` 事件，**不**静默截断。

**改动位置**：`runtime/harness/agent_runner.py` + `runtime/research/budget.py`。

### 2.4 全局每日费用预算

**现状**：**完全不存在。** 无任何按日/按累计的费用或 Token 上限。

**建议**：
- 在 Sidecar 启动时加载**每日预算**（Token 或金额，二选一作为主口径），跨任务累计。
- 每次 `token.usage` 后检查累计是否超日预算；超限则**拒绝派发新节点、拒绝启动新任务**，并置 DAG/任务为 `budget_blocked`。
- 预算持久化到 `settings`（如 `budget.daily_tokens`、`budget.daily_usd`），可配置、可重置（按日滚动）。

**改动位置**：`runtime/sidecar/server.py`（派发前的预算闸门）、`runtime/sidecar/store.py`（累计存储）。

### 2.5 DAG 节点幂等性保护

**现状**：调度循环已保证每个节点只派发一次（`RUNNING`/终态节点 `continue`），**无重复派发**。但**幂等性依赖"状态正确"**，若状态写入与派发间存在竞态（如进程重启后状态未同步），可能重复派发。

**建议**：
- 为每个节点引入**派发令牌**（`dispatch_token`，DAG 运行内唯一、持久化）。`_dispatch_node` 前校验令牌，已派发过则跳过。
- 重启后 `recover_interrupted()` 已将运行置 `interrupted`；补充：对 `interrupted` 的 DAG，**不**自动重放，需用户显式"从断点继续"，且继续时保留已派发令牌，防止重复执行。
- 节点输出以 `output_sha256` 做**去重键**：已存在相同 sha256 的交付物时跳过重新执行。

**改动位置**：`runtime/harness/dag_scheduler.py`、`runtime/sidecar/store.py`。

### 2.6 重复任务检测

**现状**：**不存在。** 无任务级去重，相同 prompt 可被反复提交。

**建议**：
- 在 `POST /v1/dag/runs` 与 Agent 任务提交入口，对 `project_id + goal/prompt` 做**规范化指纹**（去空白/规范化后哈希）。
- 若同指纹且同项目存在**未终态**的运行，返回"重复任务"提示并拒绝（或返回既有 `dag_id`）。
- 指纹记录到 `dag_runs`/`tasks`，便于审计与去重。

**改动位置**：`runtime/sidecar/server.py`（路由入口）、`runtime/sidecar/store.py`。

### 2.7 模型调用审计日志

**现状（关键缺陷）**：只有**聚合** `token.usage`（按阶段），**无请求级**日志。无法获得 HTTP 状态码、耗时、重试次数、单次请求的 `response_id` 与 `usage`。

**建议**：
- 在 adapter 模型调用**外层**新增请求级审计，每条记录：`timestamp`、`task_id`、`run_id`、`model`、`base_url`、`llm_call_index`、`response_id`、`prompt_tokens`、`completion_tokens`、`cache_read_tokens`、`http_status`、`elapsed_ms`、`attempt/retry`。
- 写入独立的 `llm_call_log` 表（或现有 `events` 的 `type='llm.call'`），**不**落明文 Key（只记 provider 与模型名）。
- 该日志是后续所有熔断与对账的基础，**优先级最高**。

**改动位置**：`runtime/adapters/openhands/adapter.py`、`runtime/sidecar/store.py`（新表/新事件类型）。

### 2.8 Provider 与 API Key 隔离

**现状**：`/v1/provider` 支持多 provider（deepseek/openai/qwen/glm/anthropic/gemini/openai-compatible），密钥统一存 DPAPI。**当前仅 DeepSeek 官方在用，无混用。**

**建议**：
- **测试与生产 Key 物理隔离**：验收测试使用**专用**测试 Key，与生产/用户主 Key 分离，避免测试消耗计入生产账户。
- **Provider 配置加白名单与只读约束**：生产环境限制可切换的 provider 集合，避免误配到第三方中转站后仍被计费。
- **记录 provider 变更审计**：`/v1/provider` POST 已写 `provider_configured` 审计，建议补充变更前后的 base_url 快照（不含 Key），便于回溯"何时切到哪个端点"。

**改动位置**：`runtime/sidecar/server.py`（provider 路由）、测试夹具 `tests/support/sidecar.py` 与 `test_rc5_dag_reliability_e2e.py`（Key 注入）。

### 2.9 异常调用熔断机制

**现状**：**完全不存在。** 无费用/速率/异常的熔断，调用一旦开始无人能拦。

**建议**：
- 建立**熔断器**，触发条件（任一）：
  1. 单任务 Token 超预算（见 2.3）；
  2. 日累计费用/Token 超预算（见 2.4）；
  3. 单任务 LLM 调用次数超上限（见 2.2）；
  4. **速率异常**：单位时间请求数突增（如超过基线 N 倍）；
  5. **错误率异常**：连续多次 HTTP 4xx/5xx 或超时。
- 熔断后**拒绝新派发**，将运行置 `circuit_open`，并发出可观测告警（事件 + UI 状态），恢复需人工确认。
- 熔断判断基于 2.7 的请求级日志，二者配合使用。

**改动位置**：`runtime/sidecar/server.py`（派发闸门）、新增 `runtime/harness/circuit_breaker.py`。

---

## 3. 定价与对账（支撑所有金额判断）

**现状**：4 个模型单价全 `NULL`、`source=unverified`，系统无法算金额。

**建议**：
- 由运维录入**已验证**的官方单价（input / output / cache 每 1k token，注明币种与来源 URL、日期），写入 `model_pricing` 并将 `source` 置 `verified`。
- `compute_cost()` 在单价就绪后自动可算，`token.usage` 的 `accumulated_cost_usd` 不再恒为 `null`。
- 定期（如每月）复核单价，过期置 `stale`。

**改动位置**：`runtime/harness/pricing.py`、`runtime/sidecar/server.py`（提供录入路由）。

---

## 4. 验收测试侧加固（针对本次"无人值守持续调用"的直接原因）

本次 FAIL 的直接原因是：**pytest e2e 启动的 Sidecar 在测试未结束时持续运行真实 DeepSeek 调用，且无整体时限。**

**建议**：
- 为 `Sidecar` fixture 增加**整体墙钟上限**（如 10–15 分钟），超时强制 `shutdown()`。
- fixture 退出时**显式**调用 `agent.shutdown()` 取消所有 live run，确保 Sidecar 不残留。
- 该测试使用**独立测试 Key**（见 2.8），并在测试开始前断言 Key 为测试专用。
- 为长耗时工具（`harvest_crossref.py`，`timeout=600`）在测试场景下调低超时，避免 Agent 长时间阻塞后仍产生新模型请求。

**改动位置**：`tests/support/sidecar.py`、`tests/integration/test_rc5_dag_reliability_e2e.py`。

---

## 5. 建议的实施优先级

| 优先级 | 事项 | 理由 |
|---|---|---|
| **P0（先做）** | 2.7 请求级审计日志、2.4 全局日预算、2.9 熔断 | 建立可观测与硬止损，缺此无法发现与拦截 |
| **P1** | 2.3 单任务 Token 预算、2.2 调用次数上限、4 测试加固 | 限制单任务与测试侧的无界消耗 |
| **P2** | 3 定价验证、2.8 Key 隔离、2.5/2.6 幂等与去重 | 提升对账能力与防误用，当前无实际事故 |

---

## 6. 验证方式（实施后）

1. **预算触发验证**：设一个很低的日预算，跑一次 DAG，确认超限后拒绝新派发且状态为 `budget_blocked`。
2. **调用上限验证**：设低 `maxLlmCalls`，确认 Agent 触顶后以 `BudgetExceeded` 停止而非继续。
3. **审计完整性验证**：跑一次任务，确认 `llm_call_log` 中每条请求都有 `http_status`、`elapsed_ms`、`response_id`。
4. **幂等验证**：重启 Sidecar 后确认无重复派发，`dispatch_token` 生效。
5. **熔断验证**：模拟错误率/速率突增，确认熔断打开且停止派发。
6. **对账验证**：单价录入后，确认 `accumulated_cost_usd` 可算，且与账户侧 Token 口径一致。

---

## 7. 未执行声明

- 本方案**仅提供建议**，未对项目代码做任何修改，未关闭任何进程，未删除任何数据。
- 所有涉及运行时状态变更的动作，均需用户显式确认后执行。
- 历史日志、数据库与证据文件全部保留，未做清理。

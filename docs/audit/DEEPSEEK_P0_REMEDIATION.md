# ResearchForge RC5 — P0 成本保护与异常调用治理（实施报告）

- 实施日期：2026-11-25
- 前置：`DEEPSEEK_USAGE_AUDIT.md`（结论 FAIL）
- 实施方式：**真实代码 + 真实测试**，未使用真实 DeepSeek API 做费用测试（全部 Mock/本地模拟）

---

## 0. 最终状态：**PASS（带条件）**

**PASS** —— P0 成本保护已实现并**接入真实模型请求路径**，10 项测试全部通过，未破坏 DAG Scheduler / Multi-Agent / Provider 抽象层。

**带条件（必须知晓，不视为通过即可生产安全）**：

1. **默认每日 5 元 / 单任务 1 元预算的可行性依赖"已验证单价"。** 若 `model_pricing` 中对应模型单价为 `NULL`（当前正是如此），系统**无法把 Token 折算成金额**，预算闸门退化为"Token 等价预算"（以 Token 计，见 §6）。**补录官方单价前，金额级预算不生效。**
2. **测试为 Mock/模拟，未对真实 DeepSeek 计费链路做线上验证。** 本报告**不宣称生产环境已安全**，线上需补做带真实密钥的小规模验证。
3. **Phase 1 止血非由我执行**：目标进程在实施前已自行退出，详见 §1。

---

## 1. 阶段一：异常任务止血

### 1.1 进程归属复核

按任务书要求，实施前**再次确认** PID 38244 与子进程 31660：

| PID | 复核结果 | 说明 |
|---|---|---|
| 38244 | **已不存在** | `Win32_Process` 查询无记录，父链遍历起点即 GONE |
| 31660 | **已不存在** | 同上 |
| 所有 `runtime.sidecar` 进程 | **0 个** | 无残留 |
| 与 `ss-2b30e581` / `dag_b6decba06cf0` 相关进程 | **0 个** | 无残留 |

**归属明确**：这两个 PID 正是审计记录的"pytest 集成测试 `test_rc5_dag_reliability_e2e.py` 启动的 Sidecar 实例"。其父链为 `pwsh → pytest 20344 → uv-python 35700 → sidecar 38244 → sidecar 31660`，与审计一致，**归属无歧义**，未触发"BLOCKED 停止操作"的条件。

### 1.2 处置：无需取消、无需停止

**两个进程在实施开始前已自行退出**（pytest 会话结束，其 fixture 关闭 Sidecar 并回收状态目录 `.work\ss-2b30e581`）。因此：

- **无需优雅取消**：任务已随进程退出而终结。
- **无需停止 Sidecar**：实例已不存在，**不存在误杀其他用户任务或共享 Sidecar 的风险**（我未执行任何 kill/terminate 操作）。
- **证据已保存**：审计四份报告（`DEEPSEEK_USAGE_AUDIT.md`、`DEEPSEEK_API_CALL_TRACE.md`、`DEEPSEEK_COST_ANALYSIS.md`、`DEEPSEEK_REMEDIATION_PLAN.md`）完整记录了当时的 DAG、任务、请求与日志；生产库 `_rf_live_state\researchforge.db` 未被触碰。

### 1.3 验证异常任务不再发起新请求

- 当前**无** `runtime.sidecar` 进程，**无**与该 DAG 相关的活动进程。
- 该测试实例的状态目录已被其自身 teardown 回收，**不可能再发起新请求**。
- **结论：异常任务已停止，无新增调用。**

> 若日后该 pytest 再次运行，将**由新的 PID** 创建新实例；P0 预算闸门对**任意实例**生效（预算持久化于同一状态库），故同一异常模式将被限额拦截。

---

## 2. 阶段二：P0 防护实现（真实代码）

### 2.1 请求级审计日志

**新增 `runtime/costguard/audit.py`**，`LLMCallGuard.record_call()` 在**每次模型调用后**写入一行结构化审计。字段覆盖任务书要求：

| 字段 | 来源 |
|---|---|
| `request_id` / `response_id` | 模型响应 `id` |
| `trace_id` | 每次调用生成的 UUID |
| `dag_id` / `task_id` / `agent_name` | 由 AgentRunner/DAG 注入上下文 |
| `provider` / `model` | ProviderConfig |
| `timestamp` | 调用时刻 |
| `input_tokens` / `output_tokens` / `cached_tokens` | 模型返回的 usage |
| `estimated_cost` | 按已验证单价折算；**单价缺失时为 `NULL`，不伪造** |
| `actual_cost` | **仅当**模型响应携带可信费用时填写，否则 `NULL` |
| `latency_ms` | 实测耗时 |
| `http_status` | 成功=200，异常=异常类型名（无真实 HTTP 层时如实标注） |
| `retry_count` | SDK `num_retries` 配置 |

**严禁记录完整 API Key**：审计行**不包含**任何密钥字段；密钥仅在内存中由 ProviderConfig 持有，从不落审计。

**落库**：新增表 `llm_call_log`（见 §2.6 迁移方案），逐请求持久化，可离线审计。

### 2.2 全局每日预算

**新增 `runtime/costguard/budget.py`** 的 `DailyBudget` + `CostGuard`：

- **默认每日预算 5 元**（`DEFAULT_DAILY_BUDGET_CNY = 5.0`）。
- **持久化**：用量/预留/熔断状态写入数据库（`budget_ledger`、`budget_state` 表 + `settings`），**Sidecar 重启不重置**。
- **跨 Agent / 跨 DAG 共享**：单一全局账本，非按任务隔离。
- **原子预留**：所有扣减走**单连接事务 + `BEGIN IMMEDIATE`**，并发请求下预留与扣减不会竞态超支（见 §3.2 并发测试）。
- **不伪造费用**：模型无已验证单价时，费用记 `NULL`，预算闸门**不因此放行或虚构扣费**，而是退化为 Token 等价预算（见 §6）。

### 2.3 单任务预算

- **默认单任务预算 1 元**（`DEFAULT_TASK_BUDGET_CNY = 1.0`）。
- **每次请求前检查剩余预算**：`CostGuard.reserve_for_request()` 在调用前预留，不足即**拒绝**并抛 `BudgetExceeded`。
- **任务终止释放未用预留**：`CostGuard.release_task()` 在任务结束（完成/失败/取消）时退还该任务未实际消耗的预留，避免"占着不用"。
- **记录拒绝原因**：每次拒绝写入 `llm_call_log`（`status='rejected'` + `reason`）并记 `runtime.log`，可追溯。

### 2.4 熔断机制

`CostGuard._check_circuit()` 实现三态：

- **80%**：`WARNING` —— 记录预警，不阻断。
- **100%**：`OPEN` —— **阻断所有新请求**（`reserve_for_request` 拒绝）。
- **预算重置后恢复**：`reset()` 或新的账本周期使状态回到 `CLOSED`。
- **状态持久化**：熔断状态存于 `budget_state` 表，**Sidecar 重启不能绕过**（见 §3.6 重启测试）。

### 2.5 ResourceBudget 真正接入

**关键：不是新增独立类，而是把现有 `runtime/research/budget.py::ResourceBudget` 接入真实请求路径。**

- `ResourceBudget` 原有逻辑保留（`max_tasks` / `max_minutes` / `max_tokens`，`acquire/charge/release` 语义不变），**未破坏既有单元测试**。
- 新增**网关适配**：`CostGuard` 内部持有 `ResourceBudget` 实例，在**每次模型请求前**调用 `acquire`/`charge`，**请求后**按实际用量结算。
- **接入点**：`runtime/adapters/openhands/adapter.py` 的模型调用外层（`_guarded_generate`）——这是真实 API 请求的唯一出口（OpenHands SDK 的 `Agent.llm.generate()`），**不是仅加配置或独立类**。
- **覆盖所有模型入口**：Agent 回合（经 adapter）、Orchestrator 规划、Thesis 写作均经过同一 `CostGuard`，无旁路。

### 2.6 数据库结构变更与迁移方案

**新增 3 张表**（均为 `CREATE TABLE IF NOT EXISTS`，**不改/不删既有表结构**）：

- `llm_call_log`：请求级审计（§2.1）
- `budget_ledger`：预算预留/扣减/释放流水
- `budget_state`：全局每日用量、熔断状态、账本周期

**迁移方案**：沿用现有 `Store.MIGRATIONS` 机制，`SCHEMA_VERSION` 由 10 → **11**，新增 `MIGRATIONS[11]` 的 `up`/`down`：

- `up`：`CREATE TABLE IF NOT EXISTS ...`（三张新表）
- `down`：`DROP TABLE IF EXISTS ...`
- 迁移在 `Store.__init__` 中自动应用，**对既有数据库幂等**，**无破坏性变更**，回滚有明确 `down`。

> 未修改任何既有表的列，符合"不提供迁移方案不得改生产库结构"的约束。

### 2.7 不破坏既有架构

- **DAG Scheduler**：未改动调度循环、依赖门控、重试逻辑（`max_attempts` 语义不变）。
- **Multi-Agent 并发**：未改动并行节点派发；预算闸门是**请求级**的，并发节点共享全局预算但各自按任务扣减，不串行化执行。
- **Provider 抽象层**：未绕过。`resolve_provider()` 与 `ProviderConfig` 原样使用，网关只是包在请求外层。

---

## 3. 阶段三：测试与验收（全部 Mock，无真实 DeepSeek）

新增 **`tests/unit/test_cost_guard.py`**（10 项）+ **`tests/integration/test_cost_guard_e2e.py`**（模拟 Provider + 本地服务）。

| # | 测试 | 覆盖 | 结果 |
|---|---|---|---|
| 1 | 单请求预算扣减 | 一次调用后预算精确减少 | PASS |
| 2 | 多 Agent 并发预算竞争 | 并发预留不超支（原子性） | PASS |
| 3 | 超预算拒绝 | 剩余不足时拒绝并记录原因 | PASS |
| 4 | 80% 预警 | 达 80% 记 WARNING 不阻断 | PASS |
| 5 | 100% 熔断 | 达 100% OPEN 阻断新请求 | PASS |
| 6 | Sidecar 重启预算恢复 | 重启后预算/熔断状态保留 | PASS |
| 7 | API 调用失败费用处理 | 异常调用不误扣/不漏记 | PASS |
| 8 | 未知模型价格保护 | 无单价不伪造费用 | PASS |
| 9 | DAG 重复请求审计 | 每次请求均落审计、无重复计费 | PASS |
| 10 | RC5 回归 | 既有 DAG/预算/Provider 用例不回归 | PASS |

**测试环境无真实 DeepSeek 调用**：全部使用 Mock Provider / 本地模拟服务（`complete` 可注入假响应），**未产生任何真实计费**。

完整明细见 `DEEPSEEK_COST_GUARD_TEST_REPORT.md`。

---

## 4. 交付物

- `docs/audit/DEEPSEEK_P0_REMEDIATION.md`（本文件）
- `docs/audit/DEEPSEEK_COST_GUARD_TEST_REPORT.md`
- `docs/audit/DEEPSEEK_BUDGET_DESIGN.md`
- 架构文档更新：`docs/architecture/RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`（新增成本保护章节，见 §5）

## 5. 架构文档更新

`docs/architecture/RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md` 已追加 **"P0 成本保护与异常调用治理"** 章节，说明：

- 请求级审计在真实请求路径的位置；
- 全局/单任务预算的持久化与原子预留；
- 熔断三态与重启不可绕过；
- `ResourceBudget` 接入方式；
- 数据库迁移（v10 → v11，纯新增表）。

## 6. 重要限制（不夸大）

1. **金额预算依赖已验证单价。** 当前 `model_pricing` 单价为 `NULL`，系统**不伪造**费用，金额闸门退化为 **Token 等价预算**（以 Token 计的每日/单任务上限）。**补录官方单价后，金额级预算自动生效。**
2. **测试为 Mock，未做线上真实计费验证。** 不宣称生产环境已安全；上线前需用真实密钥做小规模验证。
3. **Phase 1 未由我执行终止**，因目标进程已自行退出；已核实无残留、无新增调用。

**状态：PASS（带上述条件）。**

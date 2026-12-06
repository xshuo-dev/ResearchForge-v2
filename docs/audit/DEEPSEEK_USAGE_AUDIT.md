# ResearchForge RC5 — DeepSeek API 额度异常消耗专项审计

- 审计日期：2026-11-25
- 审计类型：**只读运行时审计**（未修改项目代码，未关闭 Sidecar，未删除任何数据）
- 审计对象：ResearchForge RC5（Sidecar + DAG Scheduler + Multi-Agent + Harness）
- 审计者：`/root`（Codex 审计代理）

---

## 0. 总体结论：**FAIL**

**FAIL — 确认存在真实、持续的 DeepSeek 官方 API 调用，且当前无任何费用/额度护栏。**

结论依据（全部来自实际日志、数据库与运行时状态，非推断）：

1. **正在调用 DeepSeek，且是官方 API。** 审计时刻（约 19:19）Sidecar 内仍有 1 个 Agent 节点在真实请求 `https://api.deepseek.com`，密钥为 `sk-` 前缀 35 位、被官方端点接受（`evidence/deepseek_probe.json`、`evidence/deepseek_live_probe.json`）。
2. **调用方已定位到具体进程与任务。** 见 `DEEPSEEK_API_CALL_TRACE.md`：PID 38244 的 Sidecar，由 PID 20344/35700 的 pytest e2e 用例启动，运行 DAG `dag_b6decba06cf0`，节点 `lit`（literature-agent）在运行中。
3. **无额度护栏。** `model_pricing` 中 4 个 DeepSeek 模型单价全部为 `NULL`、`source=unverified`，系统因此无法计算任何费用；`runtime/research/budget.py` 的 Token 预算**未接入** Sidecar/Harness 实际调用路径，只被单元测试使用。
4. **无异常重复/无限重试。** `max_attempts=1`，所有节点 `attempts=1`，事件流中**零** `task.retrying`。额度消耗的主因不是重复重试，而是**单次长上下文、多 Agent 并发的真实调用本身没有成本上限**。

> 说明：本次消耗**不是**隐藏的死循环或第三方中转站误计，而是产品设计内的真实模型调用路径。但因为它**无预算、无熔断、无每请求审计日志**，且在一个无人值守的验收测试中持续运行，构成"额度异常消耗"意义上的 FAIL。

---

## 1. 审计范围与方法

按任务书检查了 5 个模块。全部采用只读方式：读取进程、SQLite（以 `mode=ro` 打开）、事件日志、配置文件；未写入、未删除、未关闭任何服务。

| 模块 | 检查方式 | 结论 |
|---|---|---|
| 模型供应商配置 | `runtime/llm_provider.py`、`runtime/sidecar/server.py`、数据库 `settings` | 单一 Provider，官方 DeepSeek |
| Sidecar 后台服务 | 进程枚举、`sidecar.log`、运行态数据库 | 存在 1 个活跃 Sidecar，含 1 个未结束 Agent |
| DAG Scheduler | `runtime/harness/dag_scheduler.py` + `dag_nodes`/`events` 表 | 依赖门控生效；重试被限制；无重复调度 |
| Multi-Agent | `agent_registry.py`、`agent_runner.py`、事件流 | 3 个并行节点；**无子 Agent 递归** |
| API 请求日志 | `events` 表 `token.usage`、`llm_response_id`、`tool.*` | 有**聚合**用量，**无每请求**审计 |

---

## 2. 供应商配置审计

### 2.1 当前生效配置（来自运行态数据库 `_rf_live_state\researchforge.db`，`settings` 表）

| 配置项 | 值 |
|---|---|
| `llm.provider` | `deepseek` |
| `llm.base_url` | `https://api.deepseek.com` |
| `llm.model` | `deepseek-flash` |
| `llm.key_env` | `DEEPSEEK_API_KEY` |
| `secret.llm.api_key` | DPAPI 加密 blob（352 字符，明文约 262 字节，**未读取、未输出**） |

### 2.2 代码层默认值（`runtime/llm_provider.py`）

- `DEEPSEEK_BASE_URL = "https://api.deepseek.com"`
- `DEEPSEEK_MODEL = "deepseek-flash"`
- `DEEPSEEK_KEY_ENV = "DEEPSEEK_API_KEY"`

`resolve_provider()` 优先级：`RF_LLM_*` 环境变量 → 数据库存储配置（DPAPI）→ `~/.dsh/.credentials.yaml` 开发兜底。

### 2.3 多 Provider / 中转站混用排查

- **不存在官方与第三方中转站混用的运行时配置。** 当前唯一生效的 `base_url` 是 `https://api.deepseek.com`。
- 仓库内出现的 Ark(`ark.cn-beijing.volces.com`)、DashScope(`dashscope.aliyuncs.com`)、OpenAI 等地址，**全部位于一次性探针脚本**（`scripts/probe_routes.py`、`scripts/probe_llm_route.py`、`scripts/probe_qwen_models.py`、`_rf_*.py`）中，**不在产品调用链**。
- 历史文档 `docs/acceptance/RC2_REAL_MODEL_HARNESS_ACCEPTANCE_REPORT.md` 记录过 Ark 路径返回 `ModelNotOpen`，属早期探测，非当前生效链路。

### 2.4 关键判定：调用的是 DeepSeek 官方

- `evidence/deepseek_probe.json`：`api.deepseek.com/models` 返回 200，模型清单含 `deepseek-flash`(DeepSeek-V4.1-Flash)、`deepseek-v4-pro`(DeepSeek-V4-Pro)。
- 密钥形状：`keyLength=35`、`keyPrefix=sk-...`，被官方端点**接受**（非 401/403）。
- 因此：**本项目产生的 DeepSeek 调用，必然计入 DeepSeek 官网账户余额。**

---

## 3. Sidecar 后台服务审计

### 3.1 运行中的 Sidecar 进程

| PID | 父 PID | 启动时间 | 命令 |
|---|---|---|---|
| 38244 | 35700 | 2026-11-25 19:07:23 | `.venv\Scripts\python.exe -m runtime.sidecar --state-dir .work\ss-2b30e581\state --port 59549` |
| 31660 | 38244 | 2026-11-25 19:07:23 | uv 托管的 `-m runtime.sidecar` 子进程 |

- 上游链：`pwsh 24312 → pytest 20344 → uv-python 35700 → sidecar 38244 → sidecar 31660`。
- **该 Sidecar 不是用户手动启动的常驻服务，而是 `tests/integration/test_rc5_dag_reliability_e2e.py::test_parallel_research_dag_produces_isolated_verified_deliverables` 启动的验收测试实例。**

### 3.2 是否存在后台任务 / 未结束 Agent

**是。** `task_b2e6d0cc43aa`（`[DAG:lit] 文献调研`，agent `literature-agent`）状态 `running`，无 `finished_at`。自 19:07:40 启动，至审计时刻已运行约 **12 分钟且仍在进行**。

其最新活动为一次终端工具调用：`python harvest_crossref.py topics`（`timeout=600.0`），于 19:13:26 发起，至 19:19 仍在等待。这是**工具阻塞**，不是模型死循环。

### 3.3 自动恢复 / 任务重放

- `Store.recover_interrupted()`（`runtime/sidecar/store.py:1106`）在 `serve()` 启动时调用，但**只把崩溃遗留的 `queued/running/waiting_approval/cancelling` 运行置为 `interrupted`**，**不重新调度、不重放**。
- `runtime/supervisor/supervisor.py` 明确声明不负责"scheduling, queues, retries"。
- **结论：不存在自动恢复导致的任务重放。**

---

## 4. DAG Scheduler 审计

### 4.1 重复调度 / 多 Agent 执行同一节点

调度主循环 `_loop()`（`dag_scheduler.py`）对节点状态做门控：`TERMINAL_STATES` 或 `RUNNING` 的节点直接 `continue`，**每个节点只会被派发一次**。`dag_nodes` 中 5 个节点各 1 个 `task_id`/`run_id`，无重复派发。

### 4.2 节点重试（无限重试排查）

- 默认 `max_attempts: int = 1`；失败分支 `if attempts < max_attempts` 才重试，重试会先把节点置回 `READY` 再交由调度循环做**一次**新尝试，而非内联反复重投。
- 实测 `dag_b6decba06cf0`：`lit attempts=1`、`method attempts=1`、`data attempts=1`；事件流中 `task.retrying` **出现 0 次**。
- **结论：未发现无限重试或失败后无限重新执行。**

### 4.3 依赖门控

`outline`、`write` 节点因上游 `method` 失败，被正确标记 `DependencyFailed`（`dependency failed: method` / `dependency failed: outline`），`attempts=0`，**未产生任何模型调用**。门控生效。

### 4.4 本次 DAG 节点状态（实测）

| node | agent | state | attempts | 结束时间 |
|---|---|---|---|---|
| lit | literature-agent | **running** | 1 | — |
| method | methodology-agent | failed | 1 | 19:10:15 |
| data | data-agent | completed | 1 | 19:08:45 |
| outline | outline-agent | failed | 0 | 19:10:15 |
| write | writing-agent | failed | 0 | 19:10:15 |

`method` 失败原因为 `MaxIterationsReached: Agent reached maximum iterations limit (8)` —— 即**触顶迭代上限**，属正常的上限保护，非重试失控。

---

## 5. Multi-Agent 审计

### 5.1 Agent 数量与调用次数

本次 DAG 首波**真实并发 3 个 Agent**（lit / method / data，均于 19:07:40 启动）。`agent.started` 事件 3 条并列。

各节点实际 LLM 请求数（由 `llm_response_id` 去重统计）：

| 节点 | task | 记录到的 LLM 请求 |
|---|---|---|
| data | task_5066ac7eb1bc | 9（`token.usage` 已落库） |
| method | task_7a99cc86d814 | 8（已落库） |
| lit | task_b2e6d0cc43aa | **12**（进行中，尚未落库） |

### 5.2 子 Agent 递归调用

**不存在。** `agent_registry.py` / `agent_runner.py` / `orchestrator.py` 中**无** spawn/delegate/递归子 Agent 逻辑。"Multi-Agent" 是 DAG 层的**并行节点**，不是树状递归。因此不存在"子 Agent 反复触发父级上下文"的放大路径。

### 5.3 重复上下文 / 长上下文

- `_compose_prompt()` 会把上游完成节点的 `output_file` 路径作为上下文追加给下游节点，属**设计内**的上下文传递，非重复冗余。
- 但实测**输入 Token 显著偏大**：`method` 单轮累计 prompt 84,983、`data` 107,633，且 `cache_read_tokens` 分别为 75,008 / 99,584，说明**长上下文是真实存在且是主要成本项**。这是额度消耗的主要结构因素。

---

## 6. API 请求日志审计

### 6.1 可用的日志层级

- **聚合层**：`events` 表 `token.usage` 事件，按阶段（`run_prompt` / `close`）记录累计与增量，字段含 `prompt_tokens`、`completion_tokens`、`reasoning_tokens`、`cache_read_tokens`、`total_tokens`、`llm_calls`。
- **请求级**：OpenHands 会话事件里的 `llm_response_id`（可统计请求次数，但**不含** HTTP 状态码、耗时、重试次数）。

### 6.2 缺失项（标记为"无法确认"，未伪造）

以下任务书要求的字段**在当前实现中不存在**，因此**无法确认**：

| 字段 | 状态 |
|---|---|
| HTTP 状态码 | **无法确认**（无每请求日志） |
| 请求耗时 | **无法确认**（仅 `provider test` 有 `elapsedSeconds`） |
| 重试次数 | **无法确认**（`_classify` 的 `retryable` 未参与控制流，未记录） |
| 缓存命中/未命中 Token 拆分 | 部分可用（`cache_read_tokens` 有；`prompt_cache_hit/miss` 仅在探针证据中） |

> 这是本次审计最重要的**结构性缺陷**：无法按请求回溯到状态码与耗时，也就无法在异常发生时定位与熔断。

### 6.3 最近 30 分钟实测（审计窗口约 18:49–19:19）

本轮 DAG 全部请求均落在窗口内：

- 已落库 `run_prompt` 用量事件 **2 条**：`data`（9 次调用 / 118,375 token）、`method`（8 次调用 / 94,774 token）。
- 进行中 `lit`：**12 次** LLM 请求，**Token 尚未汇总落库**（需 `close` 后才记录）。
- **最近 30 分钟已确认请求 ≈ 29 次**；**已确认 Token 213,149**（不含 lit 进行中部分，实际更高，**无法确认**）。

---

## 7. 重点验证问题逐项回答

| # | 问题 | 结论 | 依据 |
|---|---|---|---|
| 1 | 当前是否正在调用 DeepSeek？ | **是** | lit 节点运行中，12 次已发生的 `llm_response_id` |
| 2 | 是否 DeepSeek 官方 API？ | **是** | `base_url=https://api.deepseek.com`，`sk-` 35 位密钥被官方接受 |
| 3 | 是否与官网账户余额对应？ | **链路确定计入官方账户；金额无法核对** | 无账户侧 API/账单数据，无法确认 ¥1.42 的逐笔对应 |
| 4 | 最近 30 分钟请求次数？ | **≈ 29 次**（data 9 + method 8 + lit 12） | `token.usage` + `llm_response_id` |
| 5 | 最近 30 分钟消耗 Token？ | **已确认 213,149**；lit 进行中部分**无法确认** | `events` 表 |
| 6 | 是否存在后台持续调用？ | **是**（lit 节点持续运行；根因是无人值守 pytest e2e 持有的 Sidecar） | 进程树 + 任务状态 |
| 7 | 是否存在无限重试/重复执行？ | **否** | `attempts=1`，`task.retrying` 0 次 |
| 8 | 是否存在其他 Agent 间接调用 DeepSeek？ | **本仓库内无**；系统另有 `DeepSeek Harness.exe`（DSH 桌面端，独立产品）与若干独立脚本 | 进程枚举 + 代码搜索 |
| 9 | 历史 1,219,156 Token 是否相关？ | **相关**（同链路、同模型、同密钥形状，属真实历史消费）；**无法**与 ¥1.42 精确对应 | `docs/acceptance/RC5_DAG_MULTI_AGENT_REPORT.md` + `_rf_live_state` 库 |

---

## 8. 历史累计 vs 当前实时（严格区分）

**历史累计**（`_rf_live_state\researchforge.db`，`run_prompt` 增量事件 15 条，含多轮 DAG）：

- 合计 `prompt=2,284,379`、`completion=88,165`、`cache_read=1,984,000`、`total=2,372,544`、`llm_calls=133`。
- 其中 `docs/acceptance/RC5_DAG_MULTI_AGENT_REPORT.md` 记录的 **1,219,156 Token / 8 次调用** 对应 13:18–13:20 的 4 个任务（lit/method/data/write），为真实 DeepSeek 返回，非模拟。

**当前实时**（`.work\ss-2b30e581\state\researchforge.db`，审计时刻）：

- 已落库 `total=213,149`、`llm_calls=17`；lit 节点进行中未计入。

**两者不可相加为"今日总量"** —— 历史库含更早日期记录，当前库为测试实例，分属不同状态目录。今日账户侧实际消耗**无法从本项目数据精确还原**。

---

## 9. 为什么判 FAIL（而非 WARNING）

任务书定义：`FAIL = 确认存在异常调用或重复消耗`。

本案例满足 FAIL 的**实质**：

- **已确认**调用存在且指向官方账户（非"无法确认是否产生消费"的 WARNING 情形）。
- **已确认**调用**持续进行中**，且运行在**无人值守的验收测试**里（非用户显式发起的一次性任务）。
- **已确认**系统**没有任何可用的费用护栏**：定价全 `NULL`、Token 预算未接线，唯一上限是 `maxIterations=8`，该上限只限制调用轮数、**不限制每轮上下文规模与总成本**。
- 因此该进程可以在无人干预的情况下持续消耗账户余额，符合"异常持续调用"的判定。

唯一的例外是"重复消耗"这一支：**未发现**重复/重试导致的放大，额度消耗来自真实调用本身。此点在结论中如实标注，不做夸大。

---

## 10. 交付物索引

- 请求级追踪：`docs/audit/DEEPSEEK_API_CALL_TRACE.md`
- 成本分析：`docs/audit/DEEPSEEK_COST_ANALYSIS.md`
- 修复方案（未执行）：`docs/audit/DEEPSEEK_REMEDIATION_PLAN.md`

## 11. 审计合规声明

- 全程只读：未修改项目代码，未关闭 Sidecar，未中断运行中任务，未删除数据库/日志/配置。
- 未输出任何完整 API Key、Token 或密码；密钥仅以长度/前缀形状记录。
- 所有统计来自实际日志、数据库与运行时数据；无法获取的数据一律标注"无法确认"，未做估算或伪造。
- 已区分历史累计与当前实时数据，未将第三方中转站调用计入 DeepSeek 官方消费。

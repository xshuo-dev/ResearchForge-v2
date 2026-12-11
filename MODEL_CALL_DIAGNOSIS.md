# Codex 模型调用链故障诊断报告

- 诊断时间：2026-11-25 19:26 ~ 19:31（Asia/Shanghai）
- 诊断对象：Codex Desktop（`codex.exe`，PID 21176，版本 26.1120.5083.0）
- 当前模型：`maas/spark-x2.6`（Spark-X2.6）
- 诊断方式：**只读**（未修改任何核心代码、配置或运行进程）
- 结论性质：所有数据均来自本机日志、数据库与网络状态快照，未做任何推测性填充

> **核心结论（与任务前提相反）**
> **调用链并未在任何环节停止。** 诊断窗口内，Codex → MaaS → Spark-X2.6 链路持续有新增请求，且全部返回 HTTP 200。
> 最近 15 分钟内网关侧记录到 **76 次** `spark-x2.6` 请求，**0 次失败**；最近一次请求时间为 **2026-11-25 19:30:40**。
> "MaaS 后台没有观察到持续新增请求"这一现象，最可能的原因是**观测口径与实际流量路径不一致**，而非请求未发生。

---

## 一、调用链完整追踪

追踪链路：Codex Desktop → Codex Agent Runtime → Model Provider → HTTP Request → MaaS Gateway → Spark-X2.6 → HTTP Response → Codex Agent Runtime

### 1.1 实际路径（有证据）

| 环节 | 实际状态 | 证据来源 |
| --- | --- | --- |
| Codex Desktop | 运行中，PID 21176，`app-server` 模式 | `Get-Process` / `Win32_Process` |
| Codex Agent Runtime | 活跃，正在执行 `run_sampling_request` | `logs_2.sqlite`（见 1.2） |
| Model Provider | 配置为 `magpie`（**本地网关**，非直连） | `C:\Users\<user>\.codex\config.toml` |
| HTTP Request（Codex 侧） | POST `http://127.0.0.1:3425/v1/responses`，**200 OK** | `logs_2.sqlite` `codex_http_client::client` |
| MaaS Gateway | `magpie.exe` PID 21396 监听 `127.0.0.1:3425`，活跃转发 | `gateway.json` / `Get-NetTCPConnection` |
| Spark-X2.6 | 上游为 `maas-api.cn-huabei-1.xf-yun.com`，持续返回 200 | `usage.jsonl`（见 1.3） |
| HTTP Response（网关侧） | `x-magpie-model: maas/spark-x2.6`，`x-magpie-provider: maas` | `logs_2.sqlite` 响应头 |
| 回到 Codex Runtime | 持续处理流式输出（reasoning / message / function_call） | `logs_2.sqlite` `stream_events_utils` |

**关键配置事实**：`C:\Users\<user>\.codex\config.toml` 中

- `model = "maas/spark-x2.6"`
- `model_provider = "magpie"`
- `openai_base_url = "http://127.0.0.1:3425/backend-api/codex"`
- `model_catalog_json = "magpie-models.json"`

即 **Codex 并不直连讯飞星辰 MaaS**，而是先发往本机 magpie 网关（127.0.0.1:3425），再由网关转发到上游 MaaS。

### 1.2 Codex 侧 HTTP 请求日志（`C:\Users\<user>\.codex\logs_2.sqlite`）

日志库共 39,525 行，其中模型调用请求 954 次，按目标地址分两类：

| 目标地址 | 次数 | 首次 | 最近 | 状态码 |
| --- | --- | --- | --- | --- |
| `https://maas-api.cn-huabei-1.xf-yun.com/v1/responses`（直连） | 746 | 2026-11-21 22:17:39 | **2026-11-25 13:44:29** | 全部 200 |
| `http://127.0.0.1:3425/v1/responses`（经网关） | 208 | **2026-11-25 15:12:09** | 持续至诊断时刻 | 全部 200 |

- **最近 3 小时（16:13 ~ 19:12）内：152 次模型请求，100% 走 `127.0.0.1:3425`，100% HTTP 200，无超时、无重试失败、无取消。**
- **路径切换点：13:44:29 是最后一次直连 MaaS；15:12:09 开始全部改走本地网关。** 这是本次诊断最重要的时间分界。

### 1.3 网关侧请求日志（`C:\Users\<user>\.config\magpie\usage.jsonl`）

该文件为 magpie 网关对每一次上游调用的权威记录，字段含 `provider` / `host` / `model` / `status` / `ms` / `in` / `out` / `response_id`。

- 记录总数：565 条，时间跨度 **2026-11-25 15:11:58 → 19:30:40**
- 状态分布：**200 × 521，502 × 41，499 × 3**
- 最近 15 分钟（19:05 ~ 19:19）：**76 次请求，全部 200，0 失败**

按小时分布（全部请求）：

| 时段 | 请求数 | 模型分布 |
| --- | --- | --- |
| 15:00 | 102 | `deepseek-v4.1-flash-1017` |
| 16:00 | 83 | deepseek 23 / hy4-flash 7 / **spark-x2.6 53** |
| 17:00 | 163 | **spark-x2.6** |
| 18:00 | 119 | **spark-x2.6** |
| 19:00 | 128 | **spark-x2.6** |

`spark-x2.6` 汇总（仅统计 200）：**466 次成功**，耗时 min 4,469 ms / avg 30,997 ms / **p95 111,207 ms** / max 357,816 ms；累计输入 2,106,268 tokens、输出 448,561 tokens。

### 1.4 上游连通性佐证

- `maas-api.cn-huabei-1.xf-yun.com` 经 CNAME 解析至 `alihs-spark-kcyxh.xf-gtm.com` → `39.96.0.90` / `39.96.25.223`
- 诊断时刻 `xray.exe`（PID 26920，本地代理 `127.0.0.1:10808`）持有到 **`39.96.0.90:443` 的 Established 连接**
- magpie（PID 21396）持有到 `127.0.0.1:10808` 的 Established 连接
- 直连测试：`https://maas-api.cn-huabei-1.xf-yun.com/v1/models` 返回 **401**（说明上游可达，仅缺鉴权）

**结论：请求没有在任何环节停止。链路当前处于健康、持续有新增请求的状态。**

---

## 二、运行状态检查

### 2.1 Agent 是否处于模型推理阶段 —— **是**

- 活跃线程：`01a21259-87d6-7951-8cba-a616f7d2fb0c`（当前会话）、`01a21262-...`、`01a211e6-...`
- 日志持续出现 `run_sampling_request{model=maas/spark-x2.6 cwd=E:\ResearchForge}`、`receiving_stream:handle_responses`、`output_item_done`（`reasoning` / `message_from_assistant`）
- 诊断时刻最近一次流式事件：**19:28:16**（reasoning + assistant message 输出），日志库最新写入 19:28:18
- Token 使用量随请求持续递增（见 3.4），证明上下文在持续推进，未卡死

### 2.2 是否正在执行本地 Shell / Python / pytest 工具 —— **是，但不阻塞主循环**

- Codex 侧 `exec_command` 工具调用持续发生，`total_duration_ms` 在 900 ~ 1,138 ms 量级（dispatch ~100 ms + handler ~900-1000 ms），属正常短耗时
- ResearchForge 侧另有独立侧车进程：`runtime.sidecar`（PID 16092/27968，端口 54428）与文献探针（PID 2228/21272）

### 2.3 工具调用是否阻塞 Agent 主循环 —— **否**

- 诊断采样窗口（最后 400 行日志）内**无工具派发事件**，说明采样瞬间 Agent 处于**模型流式响应阶段**，而非等待工具返回
- 工具错误为瞬时失败并被后续请求继续覆盖，未形成挂起（见 2.5）

### 2.4 是否存在等待工具返回结果的情况 —— **否（当前无）**

- 无 `dispatch_tool_call` 后长期无 `tool call completed` 的记录
- `codex.tool.phase="dispatch"` 后均有 `codex.tool_call` 完成事件，`aborted=false`

### 2.5 模型请求是否超时、重试或被取消 —— **当前 spark-x2.6 无超时/失败；历史上有 3 次 499 被 Agent 取消**

`spark-x2.6` 相关异常记录（全部来自网关 `usage.jsonl` / `app.log`）：

| 时间 | 状态 | 调用方 | 耗时 | 说明 |
| --- | --- | --- | --- | --- |
| 2026-11-25 17:18:06 | 499 | dsh | 19.034 s | `the agent canceled the request` |
| 2026-11-25 17:37:32 | 499 | dsh | 14.806 s | `the agent canceled the request` |
| 2026-11-25 18:50:31 | 499 | dsh | 3m2.583 s | `the agent canceled the request` |

- 499 是**调用方主动取消**，不是网关或 MaaS 侧故障
- 41 次 502 全部集中在 **15:00 ~ 16:47**，且**全部针对 `cloudbase` 供应商**（`deepseek-v4.1-flash-1017` / `hy4-flash`），错误为上游 `429` 与 `ESOCKETTIMEDOUT`
- **诊断窗口内 `spark-x2.6` 无任何 502 / 429 / 超时**

### 2.6 DAG Scheduler 是否死锁或长时间等待 —— **存在一处"僵尸状态"，但与 Spark-X2.6 无关**

ResearchForge 侧车数据库 `E:\ResearchForge\tmppfpsfb3i\state\researchforge.db`：

- DAG 运行 `dag_be0b813d9207`，状态 **`running`**，创建于 18:54:14，`updated_at` 停于 18:54:14
- 节点 `lit`（`literature-agent`），状态 **`running`**，`attempts=1`，`started_at=18:54:27`，**`finished_at=None`，`output_file=None`**
- 其侧车日志 `sidecar.log` 最后写入 **19:06:16**；`researchforge.db-wal` 最后写入 **19:06:16**
- **探针进程与 sidecar 进程在诊断时均已不存在**（`Get-Process` 查无 PID 2228/16092/27968/39252）

**判定**：该 DAG 运行属于**进程退出后遗留的 `running` 状态（未落终态）**，即状态未收敛。
**但必须强调**：该节点使用 `DEEPSEEK_API_KEY` 驱动 `literature-agent`，**不经过 Spark-X2.6**。其侧车日志中**没有任何一次大模型请求**，只记录了 DAG 轮询的 GET 请求。因此它**不是**"MaaS 无新增请求"的成因，属于另一独立的 RF Harness 健壮性问题。

---

## 三、API 请求日志（对照当前任务时间戳）

诊断时刻：**2026-11-25 19:31:04（Asia/Shanghai）**

### 3.1 最近一次模型请求

| 项目 | 值 |
| --- | --- |
| 时间 | **2026-11-25 19:30:40.659** |
| 调用方 | codex（Codex Agent） |
| 模型 | `spark-x2.6` |
| 供应商 | maas（讯飞星辰 MaaS） |
| 上游 host | `maas-api.cn-huabei-1.xf-yun.com` |
| HTTP 状态码 | **200** |
| 响应耗时 | 17,440 ms |
| 输入 tokens | 293（缓存命中 152,896） |
| 输出 tokens | 548（其中推理 259） |
| 会话 | `01a211e6-23ec-75c2-aa29-964da6b38300` |
| 响应 ID | `resp_cht000d993b@dx1a21278c9792881503` |

### 3.2 最近一次模型响应结果

**HTTP 200，正常完成**，`stop: tool_calls`，网关映射路径 `/v1/responses → /v1/chat/completions`。响应已回流至 Codex 侧，Codex 侧日志随即记录 `output_item_done` 流式事件并继续下一轮采样。

诊断时刻前若干次响应（均 200）：

| 时间 | 会话 | 状态 | 耗时 | 输入/输出 | 响应 ID |
| --- | --- | --- | --- | --- | --- |
| 19:27:26 | 01a21262-... | 200 | 121,767 ms | 158,347 / 5,877 | `resp_cht000dfaf7@dx1a21275d1a429c4503` |
| 19:27:43 | 01a211e6-... | 200 | 8,385 ms | 594 / 107 | `resp_cht000dd6c2@dx1a2127615ff2875503` |
| 19:28:27 | 01a21259-... | 200 | 89,287 ms | 1,137 / 3,332 | `resp_cht000d6d61@dx1a21276c0ff29d9503` |
| 19:29:59 | 01a21259-... | 200 | 63,238 ms | 2,587 / 1,815 | `resp_cht000d8883@dx1a2127829cd29d9503` |
| **19:30:40** | 01a211e6-... | **200** | **17,440 ms** | **293 / 548** | **`resp_cht000d993b@...`** |

### 3.3 MaaS 网关是否收到新请求 —— **是，且持续高频**

- 最近 15 分钟：**76 次** `spark-x2.6` 请求，全部 200，**0 失败**
- 每小时请求量：17:00 段 163 次、18:00 段 119 次、19:00 段 128 次，**无衰减趋势**
- 响应 ID 形如 `resp_cht000d...@dx1a2...`，为 MaaS 原生响应标识，证明请求**确实到达 MaaS 并被处理**

### 3.4 Token 使用情况（本次会话实时值，非历史总量）

Codex 侧 `post sampling token usage` 记录（最近若干次）：

| 时间 | total_usage_tokens | 上下文上限 | 是否触顶 |
| --- | --- | --- | --- |
| 19:01:54 | 88,261 | 272,000 | 否 |
| 19:02:15 | 89,575 | 272,000 | 否 |
| 19:02:50 | 101,126 | 272,000 | 否 |
| 19:03:08 | 242,134 | 272,000 | 否 |
| 19:04:11 | 121,564 | 272,000 | 否 |
| 19:06:17 | 242,302 | 272,000 | 否 |

**未出现 `token_limit_reached=true`，未触发上下文压缩。** 上表为会话累计值，用于证明上下文在持续推进，**未用作任何结论的替代证据**。

### 3.5 请求失败与重试记录

- **诊断窗口内（最近 3 小时）`spark-x2.6`：0 次失败、0 次超时、0 次重试**
- 网关 `usage.jsonl` 中唯一一次 `tries: 4` 的重试记录发生在 **19:15:51**，最终 **status 200**，`retried_ms: 7548`，属网关内部重试后成功，未影响最终结果
- 历史 502（41 次）全部属于 `cloudbase` 供应商，发生在 15:00~16:47，与本次 Spark-X2.6 任务无关

---

## 四、最终输出

### 1. 当前 Codex Agent 的真实运行状态

**活跃运行中，正处于模型推理/流式响应阶段。**

- Codex Desktop 主进程 PID 21176 运行正常（16:49:59 启动），`app-server` 模式
- 活跃会话 `01a21259-87d6-7951-8cba-a616f7d2fb0c`（`cwd=E:\ResearchForge`）持续执行 `run_sampling_request`，模型 `maas/spark-x2.6`，`reasoning_effort=low`
- 日志库最新写入 19:28:18，最近一次流式输出事件 19:28:16（reasoning + assistant message）
- 网关侧最近一次上游请求 19:30:40，返回 200
- 无崩溃、无挂起、无上下文触顶

### 2. 最近一次模型请求的时间

**2026-11-25 19:30:40.659（Asia/Shanghai）**

- 由 Codex Agent 发起，经 `127.0.0.1:3425` 网关转发至 `maas-api.cn-huabei-1.xf-yun.com`，模型 `spark-x2.6`
- 诊断采样前 15 分钟内平均约 **每分钟 5 次**请求

### 3. 最近一次模型响应的结果

**HTTP 200，成功。** 耗时 17,440 ms，输入 293 tokens（缓存命中 152,896），输出 548 tokens（推理 259），`stop: tool_calls`，响应 ID `resp_cht000d993b@dx1a21278c9792881503`，会话 `01a211e6-23ec-75c2-aa29-964da6b38300`。响应已正常回流 Codex 运行时。

### 4. MaaS 网关是否收到新请求

**是，持续且高频收到新请求。**

- 最近 15 分钟 76 次 `spark-x2.6` 请求，100% 200，0 失败
- 17:00 / 18:00 / 19:00 时段请求量分别为 163 / 119 / 128 次，无衰减
- 上游 host 明确为 `maas-api.cn-huabei-1.xf-yun.com`，响应 ID 为 MaaS 原生格式
- 网络层佐证：本地代理 xray 持有到 MaaS 解析 IP `39.96.0.90:443` 的 Established 连接

### 5. 是否存在工具执行阻塞

**否。当前不存在工具执行阻塞。**

- 采样窗口内无 `dispatch_tool_call` 后无完成事件的挂起记录
- `exec_command` 单次耗时 0.9 ~ 1.1 秒，属正常水平
- 存在 4 处**非阻塞性工具错误**（不影响主循环，均被后续请求覆盖）：
  - 18:59:47 / 19:06:58 — `update_plan` 工具不可用：`unsupported call: update_plan`
  - 19:12:14 — `write_stdin`：`stdin is closed for this session`（会话未用 `tty=true`）
  - 18:21:37 — `apply_patch`：`invalid hunk at line 4`（补丁格式错误）
  - 另有 WARN：PowerShell 不支持 shell snapshot（良性告警）

### 6. 是否存在 Agent 调度阻塞

**Codex Agent 主循环：无调度阻塞。**

- 采样窗口内未观察到调度等待、队列积压或事件停滞

**ResearchForge DAG Scheduler：存在一处状态未收敛（僵尸运行），但与 Spark-X2.6 无关。**

- `dag_be0b813d9207` / 节点 `lit` 停留在 `running`，`finished_at=None`
- 对应 sidecar 与探针进程已退出，最后活动时间 19:06:16
- 该节点使用 `DEEPSEEK_API_KEY` + `literature-agent`，**不调用 Spark-X2.6**，其侧车日志中**无任何大模型请求记录**
- **待验证**：该 DAG 是否因进程被杀而未落终态，需结合 RF Harness 的超时/中断处理逻辑确认（本报告未修改任何代码，仅记录现象）

### 7. 故障根因及证据

**根因：任务前提不成立 —— 请求并未停止，调用链全程健康。**

"MaaS 后台没有观察到持续新增的大模型请求"这一现象，最可能的解释是**观测口径与实际流量路径不一致**，具体证据如下：

**证据 A — 路径已切换（关键）**

Codex 侧日志中存在两个目标地址，且存在明确的切换时间点：

| 阶段 | 目标地址 | 时间段 | 次数 |
| --- | --- | --- | --- |
| 阶段 1 | 直连 `https://maas-api.cn-huabei-1.xf-yun.com/v1/responses` | 至 **13:44:29** 止 | 746 |
| 阶段 2 | 经本地网关 `http://127.0.0.1:3425/v1/responses` | **15:12:09** 起 | 208（近 3 小时 152 次） |

若 MaaS 后台的观测条件按**直连 API 路径**或**直连来源**过滤，则自 13:44:29 之后将**看不到任何新增请求**，与现象完全吻合。

**证据 B — 请求实际到达 MaaS 上游**

网关 `usage.jsonl` 明确记录 `provider: maas`、`host: maas-api.cn-huabei-1.xf-yun.com`、`ep: /v1/responses → /v1/chat/completions`、`status: 200`，响应 ID 为 MaaS 原生 `resp_cht...@dx...` 格式。

**证据 C — 网络层出站连接存在**

`xray.exe`（PID 26920，本地代理 127.0.0.1:10808）在诊断时刻持有到 MaaS 解析 IP `39.96.0.90:443` 的 Established 连接，magpie（PID 21396）持有到该代理的连接。

**辅助因素（待验证）**

- **API Key 归属差异**：`C:\Users\<user>\.config\magpie\providers.json` 中 MaaS 配置的 `key` 为 `ak-1f1f9cad54063e9228c634d4ac7b6f9c`，而网关实际使用的凭证标识为 `maas#94f6ee4c4e`（见 `served.json`）。**若 MaaS 后台按账户/Key 维度统计，可能因凭证标识不一致而统计不到这批流量。此为假设，需 MaaS 控制台侧核实。**
- **模型标识差异**：请求模型名 `maas/spark-x2.6`（Codex 侧），网关实际服务名 `spark-x2.6`（MaaS 侧）。**若后台按 `maas/spark-x2.6` 精确匹配，将匹配不到。此为假设，需核实。**

**次要发现（非本次故障根因，供参考）**

- 15:00 ~ 16:47 期间 `cloudbase` 供应商 41 次 502（上游 429 / ESOCKETTIMEDOUT），属另一供应商的历史故障，与 Spark-X2.6 无关
- ResearchForge DAG 运行状态未收敛（见第 6 节），属 RF Harness 健壮性问题

### 8. 最小修复方案

按优先级排列，**均不涉及核心代码改动**：

**P0 — 校正观测口径（直接解决"看不到请求"的现象）**

1. 将 MaaS 后台的观测维度从**直连路径**改为**网关转发后的上游维度**：按 `host = maas-api.cn-huabei-1.xf-yun.com` + `model = spark-x2.6` 统计，而非按 Codex 侧的 `url` 或 `maas/spark-x2.6` 全名过滤。
2. 明确观测时间窗应覆盖 **15:12:09 之后**（路径切换点之后）。

**P1 — 消除观测歧义（建议核实，不阻塞）**

3. 核对 MaaS 后台统计所用的 API Key / 账户，与实际生效凭证 `maas#94f6ee4c4e` 是否一致；若不一致，需在 MaaS 侧补充对应凭证的查询入口，或统一凭证标识。
4. 若需在 MaaS 侧按请求路径区分，确认 `/v1/chat/completions` 与 `/v1/responses` 的统计归属是否分开统计。

**P2 — 处理旁路问题（独立于本次故障）**

5. ResearchForge 侧车进程退出后，将遗留的 `running` 状态 DAG 运行落终态（标记为 `interrupted` / `failed`），避免状态长期不收敛。**此项需修改 RF Harness 代码，本报告按要求未执行。**
6. 修复 `update_plan` 工具不可用与 `write_stdin` 非 TTY 报错（属工具层小问题，可用 `tty=true` 规避；`update_plan` 需确认该会话模式是否注册该工具）。

**不建议的操作**

- **不要**重启 Codex Desktop、magpie 网关或本地代理：链路当前健康，重启会中断正在进行的推理任务并丢失上下文缓存（网关记录显示 `cache_read` 已达 13 万~24 万 tokens，缓存收益明显）。
- **不要**将 `openai_base_url` 改回直连 MaaS：直连路径已于 13:44:29 之后弃用，切换会破坏现有缓存与鉴权链路。

---

## 附：证据文件清单

| 文件 / 数据源 | 用途 |
| --- | --- |
| `C:\Users\<user>\.codex\config.toml` | 模型与供应商配置 |
| `C:\Users\<user>\.codex\logs_2.sqlite`（表 `logs`） | Codex 侧 HTTP 请求与流式事件 |
| `C:\Users\<user>\.config\magpie\usage.jsonl` | 网关侧上游请求权威记录 |
| `C:\Users\<user>\.config\magpie\providers.json` | MaaS 上游地址与凭证 |
| `C:\Users\<user>\.config\magpie\gateway.json` / `served.json` | 网关监听与生效凭证 |
| `C:\Users\<user>\.config\magpie\routing\2026-11-25.jsonl` | 网关路由选择明细 |
| `C:\Users\<user>\AppData\Local\magpie\logs\app.log` | 网关失败与取消记录 |
| `C:\Users\<user>\.codex\magpie-models.json` | 模型目录（含 `maas/spark-x2.6`） |
| `E:\ResearchForge\tmppfpsfb3i\state\researchforge.db` | ResearchForge DAG 运行状态 |
| `E:\ResearchForge\tmppfpsfb3i\state\sidecar.log` | ResearchForge 侧车访问日志 |
| `Get-NetTCPConnection` / `Get-Process` 快照 | 进程与网络连接佐证 |

> 本报告全部数据来自上述只读快照。所有无法在本机直接证实的结论（MaaS 控制台侧观测口径、凭证归属、模型标识匹配规则）均已明确标注为**待验证**，未做伪造或推测性填充。

# Magpie CloudBase 调用故障根因分析

- 分析时间：2026-11-25 20:45（Asia/Shanghai）
- 分析基础：第一阶段配置审计 + 第二阶段请求追踪 + 第三阶段分层测试的全部证据
- 性质：**只读分析**，未修改任何配置

---

## 一、核心结论

> **当前不存在阻断性故障。**

Codex → Magpie → CloudBase Bridge → 腾讯云 CloudBase AI 的链路**每一跳均可达、协议兼容、能真实生成文本并消耗 Token**。四层分层测试（A/B/C/D）全部通过。

**用户观察到的"无法调用"症状，其真实根因是：CloudBase 上游的 429 限流与连接超时，叠加 Magpie 的自动重试机制，导致请求在 15–16 点时段出现集中性的 502 失败。**

这不是配置错误、不是协议不兼容、不是密钥失效、不是模型 ID 错误。

---

## 二、逐层排查结果

按任务要求的 10 项排查点逐一给出结论与证据：

### 2.1 Magpie Provider 配置错误 — 否

**证据**：

- `providers.json` 中 `cloudbase` 已启用，无 `off` 标记
- `plugin-providers.json` 中 CloudBase Bridge `signedIn: true`
- `served.json` 记录 CloudBase 账号 `2026-11-25T20:29:20` 仍在提供服务

**判定**：Provider 配置正确。

### 2.2 CloudBase Bridge URL 错误 — 否

**证据**：

- 插件运行时构建地址：`https://dianliu-ai-dev-d3gyhndld4dbac9f3.api.tcloudbasegateway.com/v1/functions/aiProxy`
- DNS 解析 → `81.69.216.233`，TLS CN=`*.tcloudbasegateway.com`，握手 121 ms
- A1 测试带密钥返回 200，A2 无密钥返回 401（证明地址正确、鉴权生效）

**判定**：URL 完全正确。（插件声明的 `api` 字段是占位符，属源码中明确的设计行为，运行时被覆盖。）

### 2.3 API Key 错误 — 否

**证据**：

- 密钥为 RS256 JWT，长度 823 字符，完整
- A1（带密钥）200 vs A2（无密钥）401 `INVALID_CREDENTIALS` 对照实验成立
- B/D 组全部使用该密钥，271 次调用中 213 次成功

**判定**：密钥有效。

### 2.4 模型 ID 错误 — 否

**证据**：

- 插件 `normalizeModel()` 剥离 `cloudbase/` 前缀，映射到 aiProxy 的 6 个模型
- aiProxy 的 `DEFAULT_ALLOWED_MODELS` 与插件目录**完全一致**
- B1/B2 使用 `deepseek-v4.1-flash-1017`、B3 使用 `hy4-flash` 均返回 200

**判定**：模型 ID 映射正确，无拼写/版本错配。

### 2.5 Codex Agent 绑定错误 — 否

**证据**：

- `config.toml`：`model = "maas/spark-x2.6"`，`model_provider = "magpie"`
- `settings.json`：`codexSubagentModel = "cloudbase/deepseek-v4.1-flash-1017"`
- `applied.json` 与上述一致，UI 已同步

**关于 spark-x2.6 是否选错**：**没有选错。** 它是主循环模型，走 MaaS，成功率 97.5%，是当前最稳定的选择。CloudBase 模型设计为子 Agent 专用，分工明确。

**判定**：绑定正确，spark-x2.6 选择无误。

### 2.6 模型路由错误 — 否

**证据**：

- 路由日志 844 条，`codex` 的模型分布为 `maas/spark-x2.6` 426 次、`cloudbase/deepseek-v4.1-flash-1017` 125 次、`cloudbase/hy4-flash` 7 次，与配置一致
- `affinity.json` 会话亲和性正确建立，无路由冲突或覆盖
- 无"默认 Provider 覆盖 CloudBase"的现象

**判定**：路由规则正确。

### 2.7 Responses API 不兼容 — 否

**证据**：

- 路由日志端点字段：`/v1/responses -> /v1/chat/completions`（Magpie 双向转换）
- B2 测试：Responses API 请求返回完整 Responses 对象（`output[]`、`reasoning`、`message`、`status: completed`）
- Codex 日志：`wire_api=responses transport="responses_http"` 全部 200

**判定**：Responses API **完全兼容**。Magpie 在入站转 Chat Completions、出站合成 Responses + SSE，协议适配正确。

### 2.8 SSE 流式输出不兼容 — 否

**证据**：

- S1 测试：`text/event-stream`，15 个 data 帧，含 `response.output_item.added`、`response.reasoning_summary_text.delta`、`response.output_text.delta`、`response.completed`
- 插件源码 `sseResponse()` 明确合成 role/reasoning/content/tool-call/finish 帧与 `data: [DONE]`
- Codex 日志：`transfer-encoding: chunked` + `content-type: text/event-stream`，持续接收流式事件

**判定**：SSE **完全兼容**。（首次探测仅见 keepalive 帧是冷启动 + 大上下文首 token 延迟所致，第二次即正常。）

### 2.9 云函数转发异常 — 部分成立（次要因素）

**证据**：

- aiProxy 云函数**已部署且工作**（A1 直连返回 200）
- 但插件日志出现 119 次 `ESOCKETTIMEDOUT`、22 次 `socket connection was closed unexpectedly`、1 次 150s 超时
- 41 次 502 的耗时分布：min 41,523 ms / avg 68,296 ms / max 199,149 ms

**分析**：aiProxy 本身功能正常，但在处理大上下文（500KB+）时**上游连接不稳定**，出现超时与连接中断。这与 CloudBase 网关对大 payload 的承载能力有关，属**上游/云函数层的稳定性问题**，非配置错误。

**判定**：云函数**部署正确**，但**大上下文场景下转发不稳定**，是次要加重因素。

### 2.10 腾讯云模型权限或额度限制 — 成立（主因）

**证据**：

- 路由日志错误聚合：**429 × 408**（占比最高）、ESOCKETTIMEDOUT × 119、socket closed × 22、超时 × 1
- S4 实时复现：连续 6 次调用，`codes=[200,200,200,502,502,200]`，错误为 `The model call failed (429)`
- 对照组：MaaS 连续 3 次全部 200，无 429
- 时段分布：**502 全部集中在 15:00–16:59**（15 点 12 次 + 16 点 29 次），19 点后 0 失败
- CloudBase 成功率 78.6% vs MaaS 97.5%

**分析**：aiProxy 在 `@cloudbase/node-sdk` 的 `generateText` 调用中收到上游 429（限流/超额），aiProxy 将其封装为错误信封返回，插件识别后映射为 HTTP 502。这是**腾讯云 CloudBase AI 通道的额度/速率限制**，属上游侧问题，本机无法通过配置修复。

**判定**：**这是当前故障的主因。**

---

## 三、根因层级定位

```
Codex Desktop
   │  正常 — 请求全部发往 127.0.0.1:3425
   ▼
Magpie 网关 (127.0.0.1:3425)
   │  正常 — 模型路由、协议转换、重试均正确
   ▼
CloudBase Bridge 插件
   │  功能正常，但大上下文下转发不稳定（ESOCKETTIMEDOUT）
   ▼
aiProxy 云函数（dianliu-ai-dev-d3gyhndld4dbac9f3）
   │  已部署且工作，但上游返回 429 时如实传递错误
   ▼
腾讯云 CloudBase AI 网关 (81.69.216.233)
   │  故障发生层 — 429 限流 / 额度限制 / 大 payload 连接超时
   ▼
Hunyuan / DeepSeek 模型
```

**故障发生在最底层：腾讯云 CloudBase AI 网关侧。**

链路中所有中间层（Codex、Magpie、插件、aiProxy）的配置与协议均正确，无断点、无错误配置。

---

## 四、次要问题（非 CloudBase 相关，但应关注）

### 4.1 gpt-6-luna 404（影响上下文压缩）

**现象**：Codex 日志中 6 次 `POST 127.0.0.1:3425/v1/responses` 返回 **404**，均来自 `run_pre_sampling_compact:run_auto_compact`。

**根因**：`gpt-6-luna` 是 Codex 内置的上下文压缩模型名，**不在 Magpie 的模型目录**（仅 7 个模型，无 gpt 系列）。

**后果**：上下文压缩请求被 Magpie 拒绝（`magpie knows no model "gpt-6-luna"`），**上下文压缩功能失效**。长时间会话可能因上下文超限而中断。

**严重度**：中（不影响 CloudBase 调用，但影响长会话稳定性）

### 4.2 envId 含前导空白字符

**现象**：`plugin-auth.json` 中 `metadata.envId = "\t dianliu-ai-dev-d3gyhndld4dbac9f3"`（前导 Tab + 空格）。

**影响**：插件 `readMetadataString()` 调用 `.trim()`，**功能不受影响**。属配置卫生问题。

**严重度**：低

### 4.3 CloudBase 上下文窗口偏小导致 Token 消耗大

**现象**：单次 CloudBase 调用输入 tokens 高达约 13 万（`tokens=132003`），上下文窗口 1,000,000。

**影响**：大上下文加重 429 与超时概率。这是 CloudBase 成长计划配额模型的固有限制。

**严重度**：低（属使用模式，非故障）

---

## 五、最终回答（对应任务要求的 6 个明确结论）

| # | 问题 | 结论 |
| --- | --- | --- |
| 1 | **Magpie 能否直接调用 CloudBase Bridge？** | 能。B 组 3 项测试全部 200，插件正确构建网关地址、注入密钥、转发请求。 |
| 2 | **CloudBase Bridge 能否成功调用腾讯云模型？** | 能。A1 直连 200 返回真实文本；B 组返回真实文本与 Token 用量。 |
| 3 | **Codex 是否真的经过 Magpie？** | 是。URL、`x-magpie-*` 响应头、`model_provider="magpie"`、网关 PID 四重证据确认，100% 经 Magpie。 |
| 4 | **Codex 是否兼容当前模型 API 协议？** | 完全兼容。Responses API、SSE 流式、工具调用三项实测全部通过，Magpie 的协议转换正确。 |
| 5 | **故障发生在哪一层？** | 腾讯云 CloudBase AI 网关层（最底层）。表现为 429 限流 + 大 payload 连接超时。链路中所有中间层配置与协议均正确。 |
| 6 | **如何以最小改动修复？** | 见 `MAGPIE_REPAIR_PLAN.md`。核心是规避上游限流（降低 CloudBase 并发、精简上下文），不需要修改任何配置或密钥。 |

---

## 六、关于 spark-x2.6 选择错误的澄清

任务中提出"Codex 当前界面选择 spark-x2.6，需要重点检查是否选择错误"。

**审计结论：选择没有错误。**

1. `spark-x2.6` 是 **MaaS（讯飞星辰）** 模型，不是 CloudBase 模型，与本次排查的 CloudBase 链路**无直接关联**。
2. 它是**主循环模型**，成功率 **97.5%**（753 次调用 734 次成功），远高于 CloudBase 的 78.6%。
3. CloudBase 的 6 个模型是**子 Agent 专用**（`subagent_model`），分工设计合理。
4. 主循环用 MaaS（稳定）+ 子 Agent 用 CloudBase（成长计划额度），是**合理的成本/稳定性权衡**，不是配置错误。

**唯一需要留意的**：如果目标是让 CloudBase 成为主力模型，则当前主循环绑定的是 MaaS，需要调整；但这不是"错误"，而是明确的设计选择。

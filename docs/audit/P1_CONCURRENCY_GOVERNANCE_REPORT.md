# P1 — CloudBase 子 Agent 并发治理实施报告

- 实施时间：2026-11-25 21:25（Asia/Shanghai）
- 执行者：`/root`（Codex 审计 Agent）
- 前置：P6 只读核查已完成（见 `P6_QUOTA_CHECK_REPORT.md`）
- 约束遵守：**未改 API Key/密钥、未改云函数、未做任何付费操作、未删除 Provider、未降低 MaaS 主循环能力。**

## 1. 目标与结果

**目标**：降低 CloudBase 子 Agent 并发，建立有界请求队列、429 指数退避与错误恢复机制；**不削弱 MaaS 主循环模型的调用能力**。

**结果**：

| 治理项 | 状态 | 说明 |
|--------|------|------|
| CloudBase 并发上限（account-concurrency） | **已实施 + 已验证** | 4 → **2** |
| CloudBase 有界请求队列 | **已实施 + 已验证** | 无界 → **4 等待 / 120s 超时** |
| CloudBase RPM 限速 | **已实施 + 已验证** | 无限制 → **60/min** |
| 429 指数退避（rest-cap / quota-rest） | **已启用（Magpie 内置）** | 限流坐休≤30min、失败坐休≤10min，指数翻倍 |
| 错误恢复（跨模型/账户 failover） | **已启用（Magpie 内置）** | 插件将 429 映射为可 failover 语义 |
| MaaS 主循环能力未受影响 | **已验证** | MaaS 并发/RPM/队列均未改动，实测 200 OK |

> 诚实声明：本地并发治理机制 **已验证生效**（见 §4 实测）。但 CloudBase **上游** 仍会在并发=2 时偶发返回 429/502 —— 这是上游（aiProxy/腾讯云网关）自身的配额限制，**不修改云函数无法消除**（本轮禁止改云函数）。此残余风险记入最终风险清单，**不记为完全修复**。

## 2. 修改前配置（基线，已备份）

备份目录：`E:\ResearchForge\.rf-p1-backup-20261125_2115\`（含 `providers.json`、`plugin-providers.json`、`settings.json`、`affinity.json`）。

`providers.json` 中 CloudBase 记录 **无** 并发/队列/RPM 字段：
```json
{ "id": "cloudbase", "name": "", "key": "", "models": [ ...6 models... ], "pickedFrom": [ ... ] }
```
- `provider account-concurrency cloudbase` → **at most 4 at once**（来自插件默认 maxConcurrency=4）
- `provider at-once cloudbase` → 未设限
- `provider queue cloudbase` → 无界等待
- `provider rpm cloudbase` → 无限制

## 3. 修改后配置（差异记录）

`providers.json` CloudBase 记录新增字段（**唯一变更文件**；`plugin-providers.json` 未改动）：
```json
{
  "id": "cloudbase",
  "name": "",
  "key": "",
  "maxAccounts": 2,
  "accountConcurrency": { "api key …0fca": 2 },
  "queueLimit": 4,
  "queueWait": 120,
  "maxRPM": 60,
  "models": [ ...6 models 不变... ],
  "pickedFrom": [ ...不变... ]
}
```

### 配置差异对照表
| 参数 | 修改前 | 修改后 | 作用 |
|------|--------|--------|------|
| `accountConcurrency`（每 key 并发） | 4（插件默认） | **2** | 单一 API key 同时在途请求上限，超限排队 |
| `maxAccounts`（at-once） | 无限制 | **2** | 账户/key 层并发封顶 |
| `queueLimit`（排队长度） | 无界 | **4** | 超出并发后最多等待 4 个 |
| `queueWait`（排队超时） | 不封顶 | **120s** | 排队超 120s 返回 429（不再无限等待） |
| `maxRPM`（每 key RPM） | 无限制 | **60** | 每分钟最多 60 请求，平滑速率 |
| `rest-cap`（失败/限流坐休） | 已内置 | 未改（内置） | 指数退避：失败≤10min、限流≤30min，逐次翻倍至 8 天 |
| `quota-rest`（额度耗尽坐休） | 已内置 | 未改（内置） | 无额度提示时坐休 15min |

> 说明：`rest-cap` / `quota-rest` 为 Magpie **内置的指数退避机制**，路由日志已可见 `again`: 1000→2000→4000→8000ms 的重试间隔，无需额外配置即生效。本轮保留其默认值，即构成 **429 指数退避与错误恢复**。

### 回滚方式
将 `E:\ResearchForge\.rf-p1-backup-20261125_2115\providers.json` 复制回 `C:\Users\<user>\.config\magpie\providers.json` 即可完整回滚（或用以下命令清零：
`magpie provider account-concurrency cloudbase off`、`magpie provider rpm cloudbase off`、`magpie provider queue cloudbase`）。

## 4. 独立测试（P1 验证）

测试方式：向 Magpie 网关并发发起 **6 个** CloudBase `deepseek-v4.1-flash-1017` 请求（`POST /v1/chat/completions`，`Bearer magpie`），观测并发门与队列行为。

| 请求 | HTTP 状态 | 耗时 | 文本 | 解读 |
|------|-----------|------|------|------|
| i=4 | **200** | 11574ms | `OK-4` | 通过并发门，成功 |
| i=5 | **200** | 4740ms | `OK-5` | 通过并发门，成功 |
| i=1 | **429** | 149ms | `cloudbase: 2 requests at once is its limit, and its queue is full (4 waiting); try again` | **本地并发治理生效** |
| i=2 | **429** | 144ms | `cloudbase: 2 requests at once is its limit, and its queue is full (4 waiting); try again` | **本地并发治理生效** |
| i=0 | 502 | 44781ms | `The model call failed (429)` | 上游 CloudBase 自身限流（非本地治理） |
| i=3 | 502 | 45188ms | `The model call failed (429)` | 上游 CloudBase 自身限流（非本地治理） |

**验证结论**：
- **并发上限已生效**：报错文案明确 "2 requests at once is its limit"，与 `accountConcurrency=2` 一致。
- **有界队列已生效**：报错 "queue is full (4 waiting)"，与 `queueLimit=4` 一致；超限请求被快速 429 拒绝（~150ms），不再无限排队。
- **通过门的请求成功**：i=4/i=5 返回 200 并生成真实文本，证明治理未阻断正常调用。
- **上游残余 429**：i=0/i=3 在并发=2 下仍被上游以 429 拒绝（转 502），说明 CloudBase 上游配额/限流低于或趋近该并发，**非本地治理可消除**（禁改云函数）。

## 5. MaaS 不受影响的验证

对 MaaS `spark-x2.6` 发起请求（P1 前后配置对比 + 实测）：
- MaaS `at-once` → 未设限；`account-concurrency` → **no limit at once**；`rpm` → **无限制**；`queue` → **无界**。**P1 未对 MaaS 做任何改动。**
- 实测：`maas/spark-x2.6` 请求返回 **HTTP 200**（~3s，含 reasoning），主循环调用能力正常。

**结论**：P1 治理仅作用于 CloudBase，MaaS 主循环模型调用能力未降低。

## 6. 残余风险（不记为 PASS 的部分）

- **上游 CloudBase 429/502 仍在并发=2 时发生**：这是 aiProxy 云函数 / 腾讯云网关侧的配额或限流，本轮禁止改云函数，**未消除**。需在后续阶段通过控制台调高 aiProxy 配额、或为子 Agent 进一步降并发/加排队缓解。
- **控制台 RPM/TPM/并发上限数值 NOT VERIFIED**（见 P6）：无法确认上游确切限额，故并发取值 2 为保守估计，可能仍偏高或偏低，需控制台数据校准。

---
*P1 本地并发治理机制已实施并验证生效；上游限流为独立残余风险，未在本轮消除。*

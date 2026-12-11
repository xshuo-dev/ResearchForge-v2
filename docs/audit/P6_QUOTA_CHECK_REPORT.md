# P6 — 腾讯云 CloudBase / MaaS 配额只读核查报告

- 核查时间：2026-11-25 21:15（Asia/Shanghai）
- 核查方式：**只读**（未充值、未购买套餐、未改密钥、未改云函数、未做任何付费操作）
- 执行者：`/root`（Codex 审计 Agent）
- 环境：Magpie v0.1.4779（网关 PID 21396，`127.0.0.1:3425`）；本地 CLI 二进制 0.1.4702

## 1. 核查结论（先读这一条）

| 项目 | 结论 | 依据 |
|------|------|------|
| CloudBase 服务可达性 | **PASS** | aiProxy ping 返回 200，`service=aiProxy`，`version=1.3.0` |
| CloudBase 云函数/环境有效 | **PASS** | 环境 `dianliu-ai-dev-d3gyhndld4dbac9f3`，函数 `aiProxy`，6 个模型在线 |
| CloudBase 模型可用性 | **PASS** | 6 模型目录（hy4-flash/hy4/hy4-preview/hy3/deepseek-v4.1-flash/deepseek-v4.1-flash-1017）均可用 |
| MaaS 服务可达性 | **PASS** | `maas-api.cn-huabei-1.xf-yun.com/v1/models` 返回 200，模型 `spark-x2.6` |
| CloudBase **控制台配额/RPM/TPM/剩余额度** | **NOT VERIFIED** | 本机无 `tcb`/`tccli`/`cam` CLI，无 CAM/TCCLI 凭据，无法读取控制台 |
| MaaS **控制台配额/剩余额度** | **NOT VERIFIED** | 同上，无控制台/CLI 访问路径 |
| CloudBase 429 速率/并发限流 | **确认存在（观测到）** | 当日路由日志 1105/1637 次尝试（67.5%）返回 429 |
| 是否发生任何配置/付费变更 | **否** | 本阶段仅执行只读命令 |

> **明确声明**：控制台侧的 **RPM、TPM、并发上限、增长计划（growth-plan）剩余额度** 无法从本机读取。本报告仅呈现 **本地可观测** 的调用统计与限流证据，控制台限额项目一律标记 **NOT VERIFIED**，不臆测、不外推为 PASS。

## 2. 只读核查范围与方法

### 2.1 命令清单（全部只读）
- `magpie providers`、`magpie models`、`magpie quota <provider>`、`magpie accounts`
- `magpie usage today|7d`、`magpie provider account-concurrency/at-once/queue/rpm/rest-cap/quota-rest <id>`
- `magpie settings get <key>`、`magpie plugin dump`
- 直接 HTTP：aiProxy `POST /v1/functions/aiProxy`（鉴权与未鉴权两种）、`GET /v1/models`

### 2.2 本机可用工具
- `magpie` CLI 可用，网关在线。
- `tcb`（腾讯云 CloudBase CLI）、`tccli`（腾讯云 API CLI）、`cam`（访问管理）**均未安装**。
- 环境变量中 **无** `TENCENT_*`/`TC3_*`/`CAM_*`/`SECRET_*` 等控制台凭据；仅有 `ARK_API_KEY`、`ARK_CODING_PLAN_CN_API_KEY`（与 CloudBase/MaaS 控制台无关）。
- 因此 **无法** 通过官方 CLI 调用腾讯云配额/计费/RPM 查询接口。

## 3. CloudBase 连通性实测

| 探测项 | 目标 URL | HTTP 状态 | 说明 |
|--------|----------|-----------|------|
| aiProxy ping（已鉴权） | `https://dianliu-ai-dev-d3gyhndld4dbac9f3.api.tcloudbasegateway.com/v1/functions/aiProxy` | **200** | `{"ok":true,"service":"aiProxy","version":"1.3.0",...}`，6 模型在线 |
| aiProxy 空 event | 同上（POST，无 model） | 200 | `INVALID_REQUEST`，证明云函数已部署且路由正常 |
| CloudBase `/v1/models` | `.../v1/models` | 404 | 该网关不暴露 OpenAI 风格模型列表（协议由 aiProxy 承载，非缺陷） |
| 未鉴权 ping | 同上（无 API Key） | **401** | 证明鉴权生效，密钥有效（未鉴权被正确拒绝） |

**结论**：CloudBase Bridge → aiProxy 云函数 → 腾讯云模型网关 的 **链路可达且鉴权正常**。

## 4. MaaS 连通性实测

| 探测项 | 目标 URL | HTTP 状态 | 说明 |
|--------|----------|-----------|------|
| MaaS `/v1/models` | `https://maas-api.cn-huabei-1.xf-yun.com/v1/models` | **200** | 返回 `spark-x2.6` |

**结论**：MaaS 主模型通道可达。

## 5. 本地观测的调用统计（当日 2026-11-25，路由日志）

路由日志：`C:\Users\<user>\.config\magpie\routing\2026-11-25.jsonl`（1282 条顶层记录）。

### 5.1 顶层请求（按 Provider）
| Provider | 顶层请求数 |
|----------|-----------|
| maas | 813 |
| cloudbase | 478 |

### 5.2 CloudBase 尝试级错误分布（含重试，共 1637 次尝试）
| 错误码 / 类型 | 次数 | 占比 |
|--------------|------|------|
| **429** | **1105** | **67.5%** |
| ESOCKETTIMEDOUT | 171 | 10.4% |
| 其他（other） | 23 | 1.4% |
| 成功（200） | 337 | 20.6% |

- CloudBase 顶层请求成功率：200=478 中成功约 221–337（含重试后成功），失败以 **429 限流** 为绝对主因。
- **429 是 CloudBase 故障的主导根因**，指向上游（腾讯云网关 / aiProxy）的 **速率或并发配额触顶**，而非鉴权或模型不存在。

### 5.3 MaaS 对照
| 错误 | 次数 |
|------|------|
| 成功（200） | 796 |
| 其他（含 "the model answered nothing"） | ~5 |

- MaaS 稳定性显著优于 CloudBase（成功率约 99%+），无 429 洪峰。**印证 MaaS 主循环模型能力正常，P1 不得削弱。**

## 6. Magpie 观测到的 CloudBase 限流配置（只读现状）

| 配置项 | 当前值 | 含义 |
|--------|--------|------|
| `provider account-concurrency cloudbase` | **at most 4 at once** | 单一 API key 并发上限=4 |
| `provider at-once cloudbase` | 未设限（every account/key takes requests） | 账户/key 层并发未单独封顶 |
| `provider queue cloudbase` | 无界等待，等待时长不封顶 | 超出并发后排队，无上限、无超时 |
| `provider rpm cloudbase` | 无限制 | 每 key 每分钟请求数不设限 |
| `provider rest-cap cloudbase` | 失败坐休≤10min，限流坐休≤30min（指数翻倍，上限 8 天） | 失败/限流的退避坐休机制 |
| `provider quota-rest cloudbase` | 无额度提示时坐休 15min | 额度耗尽坐休 |
| 插件层 `maxConcurrency` | **4**（`plugin-providers.json`） | CloudBase 插件自带并发门 |

**关键观察**：
1. Magpie **已内置** 请求队列 + 指数退避（路由日志可见 `again`: 1000→2000→4000→8000ms 的重试间隔）。
2. 但 **并发上限仅 4**，且 **RPM 不设限**；高并发子 Agent（如 DSH/Codex 子任务）同时发起时，极易在 aiProxy/腾讯云网关侧触发 **429**。
3. 插件错误文案明确提示：遇到并发/限流码应 **"lower magpie.maxConcurrency for this provider"**。

## 7. 配额/额度本地可观测项

- **CloudBase 剩余额度**：NOT VERIFIED（无 balance endpoint，控制台不可达）。
- **MaaS 剩余额度**：NOT VERIFIED（同上）。
- **Token 消耗**（本地观测，非控制台额度）：
  - CloudBase 当日约 41M tokens（462 次调用，约 $6.27），账户 `API key …0fcA` 当日 89%。
  - MaaS 当日约 5.3M tokens（810 次调用，无价格标注）。
- **RPM/TPM**：本地仅能推算 CloudBase 平均 RPM≈75、峰值 20:00 约 286/h（来自前序探针，本次复核一致）；**真实控制台 RPM/TPM 上限值 NOT VERIFIED**。

## 8. 明确未验证清单（不得记为 PASS）

- 腾讯云控制台的 **RPM / TPM / 并发上限** 具体数值。
- **增长计划（growth-plan）剩余 Token 额度 / 到期时间**。
- CloudBase/MaaS 的 **账户余额 / 套餐余量**。
- 任何需要控制台或官方 API 才能读取的配额项。

> 以上项目在补充控制台访问（安装 `tcb`/`tccli` 并配置 CAM 凭据，或人工提供控制台截图/数据）前，一律保持 **NOT VERIFIED**。

## 9. 对 P1 的输入（供后续阶段使用，非结论）

- P1 目标应为：**在不削弱 MaaS 主循环的前提下，降低 CloudBase 子 Agent 并发、建立有界请求队列与 429 指数退避**。
- 现有可调控杠杆（均为 Magpie 官方提供、无需改云函数）：`provider at-once`、`provider account-concurrency`、`provider queue`、`provider rpm`、`provider rest-cap`、插件 `maxConcurrency`。
- 观测证据（429 占 67.5%、并发上限=4、RPM 无限制）支持通过 **降低并发 + 限制 RPM + 有界队列** 缓解 429。

---
*本报告为只读核查结果，未对任何配置做写入变更。P1/P4 的修改与回滚见后续报告。*

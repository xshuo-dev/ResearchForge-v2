# Magpie CloudBase 配置审计报告

- 审计时间：2026-11-25 20:30 ~ 20:45（Asia/Shanghai）
- 审计方式：**只读**（未修改任何 Magpie / Codex 配置、密钥或云函数）
- 审计对象：`C:\Users\24866\.config\magpie\` 全量配置、`C:\Users\24866\.codex\config.toml`、CloudBase Bridge 插件源码

---

## 一、审计范围与证据来源

| 来源 | 路径 | 用途 |
| --- | --- | --- |
| Magpie 网关配置 | `~/.config/magpie/gateway.json` | 网关监听地址、PID、版本 |
| Magpie 全局设置 | `~/.config/magpie/settings.json` | 各 Agent 模型绑定 |
| Magpie 用户 Provider | `~/.config/magpie/providers.json` | 用户侧 Provider 与模型列表 |
| Magpie 插件 Provider | `~/.config/magpie/plugin-providers.json` | 插件声明的 Provider 元数据 |
| Magpie 插件鉴权 | `~/.config/magpie/plugin-auth.json` | CloudBase API Key 与环境元数据 |
| Magpie 已应用配置 | `~/.config/magpie/applied.json` | 已写入各 Agent 的实际字段 |
| Magpie 亲和性 | `~/.config/magpie/affinity.json` | 会话级模型亲和性 |
| Magpie 用量日志 | `~/.config/magpie/usage.jsonl` | 每次上游调用的权威记录 |
| Magpie 路由日志 | `~/.config/magpie/routing/2026-11-25.jsonl` | 路由决策与重试记录 |
| Magpie 应用日志 | `~/AppData/Local/magpie/logs/app.log` | 插件 debug/warn/error |
| Codex 配置 | `~/.codex/config.toml` | Codex 模型、Provider、Base URL |
| Codex 模型目录 | `~/.codex/magpie-models.json` | Codex 可见的模型列表 |
| Codex 请求日志 | `~/.codex/logs_2.sqlite` | Codex 侧 HTTP 请求/响应 |
| CloudBase Bridge 插件 | `~/.config/magpie/plugins/node_modules/opencode-cloudbase-bridge/` | 插件源码、aiProxy 云函数源码 |

> **脱敏说明**：本报告不输出任何密钥内容。密钥仅以类型、长度、前缀形式描述。

---

## 二、网关与版本

`gateway.json`：

| 字段 | 值 |
| --- | --- |
| addr | `127.0.0.1:3425` |
| pid | 21396 |
| serves | `app` |
| version | `0.1.4779` |
| started | `2026-11-25T06:26:34Z` |

网关在本机 `127.0.0.1:3425` 正常监听，`/v1/models` 返回 200 并列出 7 个模型。

---

## 三、Provider 配置审计

### 3.1 `providers.json`（用户侧 Provider）

| Provider | 状态 | 说明 |
| --- | --- | --- |
| `cloudbase` | **启用** | `key` 与 `name` 均为空字符串，模型列表 6 个；真实密钥由插件层提供 |
| `zcode` | **关闭** | `off: true`，`noModels: true` |
| `maas` | **启用** | `baseAPI: chat`，`chat: https://maas-api.cn-huabei-1.xf-yun.com/v1`，含明文 API Key |

**关键发现**：`cloudbase` 在用户侧 Provider 中的 `key` 为空，这是**预期设计**——CloudBase 的 API Key 存放在插件鉴权层（`plugin-auth.json`），由插件在调用时注入 `Authorization` 头。这不是配置缺失。

### 3.2 `plugin-providers.json`（插件声明）

CloudBase Bridge 插件声明：

| 字段 | 值 | 判定 |
| --- | --- | --- |
| `id` | `cloudbase` | 正确 |
| `name` | `CloudBase Bridge` | 正确 |
| `npm` | `@ai-sdk/openai-compatible` | 正确 |
| `api` | `https://placeholder.api.tcloudbasegateway.com/v1` | **占位符，非真实地址** |
| `authType` | `api` | 正确 |
| `signedIn` | `true` | 正确 |
| `accountId` | `""`（空） | 正常，由 metadata 补充 |
| 模型数 | 6 个（hy4-flash / hy4 / hy4-preview / hy3 / deepseek-v4.1-flash / deepseek-v4.1-flash-1017） | 正确 |

**关键发现**：插件声明的 `api` 字段是占位符 `https://placeholder.api.tcloudbasegateway.com/v1`。这**不是错误**——插件源码注释明确写道：

> `loader.baseURL always overrides this; keep a harmless placeholder.`

插件在运行时通过 `gatewayBase(cfg)` 动态构建真实地址：`https://{envId}.api.tcloudbasegateway.com/v1/functions/{functionName}`。实际调用日志证实该地址工作正常。

### 3.3 API Base URL 审计

| 层 | 实际地址 | 来源 |
| --- | --- | --- |
| Magpie 网关 | `http://127.0.0.1:3425` | `gateway.json` |
| Codex → Magpie | `http://127.0.0.1:3425/v1/responses` | `config.toml` `[model_providers.magpie]` |
| CloudBase 网关 | `https://dianliu-ai-dev-d3gyhndld4dbac9f3.api.tcloudbasegateway.com/v1/functions/aiProxy` | 插件运行时构建 |
| MaaS 上游 | `https://maas-api.cn-huabei-1.xf-yun.com/v1` | `providers.json` |

DNS + TLS 实测：

- `dianliu-ai-dev-d3gyhndld4dbac9f3.api.tcloudbasegateway.com` → `81.69.216.233`，TLS CN=`*.tcloudbasegateway.com`，121 ms ✅
- `maas-api.cn-huabei-1.xf-yun.com` → `39.96.25.223`，TLS CN=`*.cn-huabei-1.xf-yun.com`，106 ms ✅

**URL 全部正确，无拼写错误、无多余路径、无端口错误。**

### 3.4 API Key 引用与有效性

| 项 | 值（脱敏） | 判定 |
| --- | --- | --- |
| 存放位置 | `~/.config/magpie/plugin-auth.json` → `cloudbase.key` | ✅ 插件层，非用户 Provider 层 |
| Key 类型 | JWT（`eyJhbGci...` 开头） | ✅ CloudBase 服务端 API Key |
| Key 长度 | 823 字符 | ✅ 完整 |
| Key 前缀 | `eyJhbGci` | ✅ RS256 JWT |
| 元数据 | `envId` / `functionName` / `region` | ✅ |

**有效性验证（A2 对照组）**：不带密钥直接调用 CloudBase 网关 → **401 INVALID_CREDENTIALS**；带密钥调用 → **200 OK**。证明密钥**有效且被正确注入**。

**隐患（非故障）**：`plugin-auth.json` 中 `metadata.envId` 的值实际为 `"\t dianliu-ai-dev-d3gyhndld4dbac9f3"`（含前导 Tab+空格）。插件源码 `readMetadataString()` 调用了 `.trim()`，因此**不影响功能**，但属配置卫生问题。

### 3.5 模型 ID 映射审计

| Magpie 模型 ID | aiProxy 模型 ID | 映射方式 | 判定 |
| --- | --- | --- | --- |
| `cloudbase/hy4-flash` | `hy4-flash` | 插件 `normalizeModel()` 剥离 `cloudbase/` 前缀 | ✅ |
| `cloudbase/hy4` | `hy4` | 同上 | ✅ |
| `cloudbase/hy4-preview` | `hy4-preview` | 同上 | ✅ |
| `cloudbase/hy3` | `hy3` | 同上 | ✅ |
| `cloudbase/deepseek-v4.1-flash` | `deepseek-v4.1-flash` | 同上 | ✅ |
| `cloudbase/deepseek-v4.1-flash-1017` | `deepseek-v4.1-flash-1017` | 同上 | ✅ |

aiProxy 云函数的 `DEFAULT_ALLOWED_MODELS` 与插件目录完全一致（6 个模型），无 ID 拼写错误、无版本错配。

### 3.6 Codex Agent 模型绑定审计

`settings.json`：

```json
"codexSubagentModel": "cloudbase/deepseek-v4.1-flash-1017"
```

`applied.json`（Magpie 已写入 Codex 的字段）：

```json
"codex": {
  "fields": {
    "model": "maas/spark-x2.6",
    "subagent_model": "cloudbase/deepseek-v4.1-flash-1017"
  }
}
```

`config.toml` 实际值：

```toml
model = "maas/spark-x2.6"
model_provider = "magpie"
openai_base_url = "http://127.0.0.1:3425/backend-api/codex"
model_catalog_json = "magpie-models.json"
```

**结论**：
- **主循环模型** = `maas/spark-x2.6`（讯飞星辰 MaaS，非 CloudBase）
- **子 Agent 模型** = `cloudbase/deepseek-v4.1-flash-1017`（腾讯云 CloudBase）

**spark-x2.6 选择**：**没有选错**。它是主循环模型，走 MaaS，成功率 97.5%，是当前最稳定的选择。CloudBase 模型仅用于子 Agent / 协作调用。

### 3.7 Codex 启用开关

`[model_providers.magpie]` 在 `config.toml` 中**存在且启用**，`wire_api = "responses"`，`experimental_bearer_token = "magpie"`。Codex 的 `model_provider = "magpie"` 指向该配置。**开关正常。**

### 3.8 模型路由规则

路由日志（`routing/2026-11-25.jsonl`，844 条）显示：

| Agent | 调用次数 | 使用的模型 |
| --- | --- | --- |
| `codex` | 513 + 40（collab_spawn）+ 5（thread_title） | `maas/spark-x2.6` 426 次、`cloudbase/deepseek-v4.1-flash-1017` 125 次、`cloudbase/hy4-flash` 7 次 |
| `dsh` | 278 | （独立 Agent） |
| `claude` | 8 | （独立 Agent） |

`affinity.json` 显示会话级亲和性已正确建立：

- `cloudbase/deepseek-v4.1-flash-1017|<session_id>` → `rest: cloudbase`
- `maas/spark-x2.6|<session_id>` → `rest: maas`

`auto-picks.json`：`{"vision":"cloudbase","seeded":true}` — 视觉任务默认走 CloudBase，属预期配置。

**路由规则无冲突、无覆盖、无循环。**

### 3.9 是否存在默认 Provider 覆盖 CloudBase Bridge

**否。** 审计结论：

1. `providers.json` 中 `cloudbase` 未被任何 `off` 标记覆盖。
2. `plugin-providers.json` 中 CloudBase Bridge 处于 `signedIn: true` 状态。
3. `served.json` 同时记录了 `maas#94f6ee4c4e` 与 `plugin@api key ...0fca`（即 CloudBase）的最近服务时间，两者并行工作。
4. 路由日志中 CloudBase 与 MaaS 调用互不干扰，无"被替换"痕迹。

### 3.10 配置文件与 UI 显示一致性

| 项 | 配置文件 | UI 预期 | 一致性 |
| --- | --- | --- | --- |
| Provider 列表 | cloudbase / zcode / maas | 三个 Provider | ✅ |
| CloudBase 模型数 | 6 个 | 6 个 | ✅ |
| `/v1/models` 返回 | 7 个模型（含 maas/spark-x2.6） | 与 catalog 一致 | ✅ |
| Codex 主模型 | `maas/spark-x2.6` | 界面显示 spark-x2.6 | ✅ |
| Codex 子模型 | `cloudbase/deepseek-v4.1-flash-1017` | settings.json 一致 | ✅ |

**唯一不一致点**：`plugin-providers.json` 的 `api` 字段是占位符。这是插件源码中**有意设计**的占位，UI 不会直接使用该字段（实际地址由运行时构建），不构成实际不一致。

---

## 四、第一阶段审计结论

| # | 检查项 | 结论 |
| --- | --- | --- |
| 1 | Provider 配置 | ✅ 正确，CloudBase Bridge 已启用 |
| 2 | CloudBase Bridge 配置 | ✅ 正确，插件已登录（signedIn: true） |
| 3 | API Base URL | ✅ 正确，运行时构建的网关地址可达 |
| 4 | API Key 引用及有效性 | ✅ 有效，401/200 对照实验证明 |
| 5 | 模型 ID 映射 | ✅ 正确，前缀剥离逻辑无误 |
| 6 | Codex Agent 模型绑定 | ✅ 正确，主循环 maas + 子 Agent cloudbase |
| 7 | Codex 启用开关 | ✅ 正确，`[model_providers.magpie]` 启用 |
| 8 | 模型路由规则 | ✅ 正确，无冲突无覆盖 |
| 9 | 默认 Provider 覆盖 | ✅ 不存在覆盖 |
| 10 | 配置与 UI 一致性 | ✅ 一致（仅插件 api 占位符为设计行为） |

**第一阶段未发现导致"无法调用"的配置错误。**

**发现的两个非阻断性卫生问题：**

1. `plugin-auth.json` 中 `envId` 含前导 Tab+空格（插件已 trim，不影响功能）。
2. `providers.json` 中 `cloudbase.key` 为空字符串（密钥在插件层，属预期设计）。

详细故障定位见 `MAGPIE_ROOT_CAUSE.md`。

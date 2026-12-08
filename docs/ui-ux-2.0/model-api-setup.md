# 模型 API 接入指南（按真实代码）

## 一、两条合法接入路径

### 路径 A：界面配置（推荐，桌面端）

入口：`/models`（左侧导航「扩展与集成 → 模型中心」）

表单字段对应后端 `POST /v1/provider`：

| 表单字段 | 请求字段 | 作用 |
|---|---|---|
| 供应商 | `provider` | 必填，白名单：`deepseek` / `openai` / `openai-compatible` / `qwen` / `glm` / `anthropic` / `gemini` |
| Base URL | `baseUrl` | 自定义网关或多区域端点 |
| 模型 ID | `model` | 例如 `deepseek-flash`、`gpt-4o-mini` |
| API Key | `apiKey` | 存入本机密文仓库（Windows 为 DPAPI），任何接口都不回显明文 |

保存后点「测试连接」→ `POST /v1/provider/test`，真实调用一次 `litellm.completion`，返回 `ok` 或真实错误。

持久化位置：`settings` 表中的 `llm.provider` / `llm.base_url` / `llm.model` / `llm.key_env`，密钥走 `secrets`（DPAPI）。

### 路径 B：环境变量（运维覆盖）

| 变量 | 作用 |
|---|---|
| `RF_LLM_PROVIDER` | 供应商名 |
| `RF_LLM_BASE_URL` | 端点，默认 `https://api.deepseek.com` |
| `RF_LLM_MODEL` | 模型，默认 `deepseek-flash` |
| `RF_LLM_KEY_ENV` | 密钥所在环境变量名，默认 `DEEPSEEK_API_KEY` |
| `DEEPSEEK_API_KEY`（或 `RF_LLM_KEY_ENV` 指向的变量） | 真实密钥 |

## 二、真实优先级（`runtime/sidecar/server.py` `_provider_factory`）

1. 只要设置了任意 `RF_LLM_*` → **完全使用环境变量**，忽略界面保存值（运维覆盖优先）。
2. 否则使用界面保存值；缺失项回退到默认值。
3. 密钥解析顺序：`进程环境变量` → `本机密文仓库(DPAPI)` → `~/.dsh/.credentials.yaml`（开发兜底）。

> 注意：第 3 步读取的是 `key_env` 指向的环境变量。也就是说，即使你在界面保存了 Key，若进程环境里存在同名变量，环境变量优先。

## 三、这次修掉的一个真问题

对话页输入框上方的模型下拉（自动 / DeepSeek / OpenAI / …）**之前是装饰性的**：`modelChoice` 只被 set，没有任何请求读取它，选 OpenAI 不会切换任何东西。

已改为选择即调用真实接口：

```
选择供应商 → live.setProviderConfig({ provider }) → 写入 llm.provider
自定义端点 → provider = "openai-compatible"
选择「自动」 → 不改变任何配置（表示沿用模型中心当前设置）
```

失败会弹出真实错误，不会静默失败。

## 四、仍需你手动做的一步

切换供应商后，**新供应商的 Key 仍需在模型中心填写**。后端没有「跨供应商复用同一把 Key」的逻辑，也不会伪造成功。切换后若未配置 Key，`/v1/provider/test` 和任何模型调用都会返回明确的「key 未设置」错误。

## 五、验证

- web/desktop `tsc --noEmit`：通过
- `build:web`：通过
- 下拉框已接入 `setProviderConfig`；`modelChoice` 不再是死代码

# ResearchForge 模型 Provider 适配层（Provider Adapter）报告

**文档**: `docs/architecture/RESEARCHFORGE_PROVIDER_ADAPTER_REPORT.md`
**日期**: 2026-11-23（Asia/Shanghai）
**范围**: 统一模型 Provider Adapter 的现状、目标架构与多模型扩展计划（P1）
**配套**: `RESEARCHFORGE_HARNESS_ARCHITECTURE_AUDIT.md`、`RESEARCHFORGE_CONVERSATION_WORKSPACE_REPORT.md`、`RESEARCHFORGE_AGENT_REGISTRY_REPORT.md`
**约束**: 保留现有模型调用链，使用最小必要改动实现 Provider 抽象；不同供应商的 API 差异不放到 Agent 内部处理；Provider 配置不能只是外观表单

---

## 1. 目标

建立统一 **Provider Adapter**，向上为 Harness Orchestrator、Agent、Thesis 等提供一致的模型调用接口，向下适配不同供应商的 API 差异。目标能力：

- API Key 安全保存；
- Base URL 配置；
- Model ID 配置；
- 连接测试；
- 模型能力声明；
- 工具调用适配；
- 流式输出；
- Token 统计；
- 成本记录；
- 失败处理；
- 模型路由。

**约束**：供应商 API 差异收敛在 Adapter 层，Agent 内部不感知各供应商差异；UI 不直接调用模型 API。

---

## 2. 现状（PARTIAL）

现有实现位于 `runtime/llm_provider.py`，判定为 **PARTIAL**：

- `ProviderConfig`（frozen dataclass）：`name` / `base_url` / `model` / `key_env` / `api_key` / `key_source`，含安全脱敏的 `describe()`（只暴露 `keyPresent`、`keyLength`、`keyPrefix`，不泄露密钥）；
- `resolve_provider()`：环境变量优先（`RF_LLM_PROVIDER` / `RF_LLM_BASE_URL` / `RF_LLM_MODEL` / `RF_LLM_KEY_ENV`），默认 DeepSeek；无环境变量时回退读取 `~/.dsh/.credentials.yaml`（开发兜底，不落盘、不写日志）；
- `litellm_model()`：为 litellm 补齐 `openai/` 前缀，解决裸模型名歧义；
- `require_key()`：缺失密钥时抛出 `ProviderError`，不静默降级。

**现状缺口**（未在本轮 P0 重写，属 P1）：

- 仅单 Provider（DeepSeek 为默认）+ 环境变量级切换；
- 无多 Provider Adapter 抽象（能力声明、连接测试、工具调用适配、流式、token/成本记账、路由）；
- 无 Key 的持久化安全存储（当前仅环境/凭据文件读取）；
- 模型中心 UI 仅显示 Key 是否存在，非完整配置表单。

**既有真实链路保持**：`resolve_provider` + litellm 的 DeepSeek 调用链真实可用，实测命中 `https://api.deepseek.com` 真实端点。P0 的 Orchestrator 与 Agent 均复用该链路，未引入新客户端，未破坏真实调用。

---

## 3. 目标架构：统一 Provider Adapter

在 `runtime/llm_provider.py` 现有基础上做**最小必要改动**，抽出 Adapter 抽象：

```
Harness Orchestrator / Agent / Thesis
        │  统一接口：complete() / stream() / complete_with_tools() / usage()
        ▼
   Provider Adapter（统一抽象）
   ├── ProviderAdapter（基类）：配置校验、密钥解析、能力声明、失败处理、token/成本记录
   ├── OpenAICompatibleAdapter   （DeepSeek / 自定义 OpenAI-Compatible 端点）
   ├── OpenAIAdapter
   ├── AnthropicAdapter
   ├── GeminiAdapter
   ├── QwenAdapter
   ├── GLMAdapter
   └── ProviderRegistry / ProviderRouter（模型路由）
        │  复用 litellm 作为底层传输（已接入）
        ▼
   真实模型端点
```

**接口契约**（Agent 与上层只见统一接口，不见供应商差异）：

- `complete(messages, **opts)`：非流式补全，返回标准响应 + usage；
- `stream(messages, **opts)`：流式输出；
- `complete_with_tools(messages, tools, **opts)`：工具调用适配（把各供应商 tool-calling 差异收敛于此）；
- `usage(response)`：Token 统计；
- `capabilities`：能力声明（是否支持工具调用、流式、JSON、长上下文等）；
- `test_connection()`：连接测试；
- `describe()`：脱敏配置。

---

## 4. 优先支持的 Provider

| Provider | 适配方式 | 说明 |
| --- | --- | --- |
| DeepSeek | OpenAI-Compatible | 现状默认，已验证真实调用 |
| OpenAI | OpenAI Adapter | 官方 API |
| Anthropic | Anthropic Adapter | 消息/工具调用格式差异在 Adapter 内转换 |
| Gemini | Gemini Adapter | 独立端点与请求格式 |
| Qwen | OpenAI-Compatible / 官方 | 兼容 OpenAI 协议或官方端点 |
| GLM | OpenAI-Compatible / 官方 | 兼容 OpenAI 协议或官方端点 |
| OpenAI-Compatible 自定义端点 | OpenAICompatibleAdapter | 用户自定义 Base URL + Model ID |

> 各供应商的鉴权头、消息格式、工具调用、流式分块等差异全部在 Adapter 内处理，Agent 不感知。

---

## 5. 能力清单与落点

| 能力 | 现状 | P1 落点 |
| --- | --- | --- |
| API Key 安全保存 | 环境变量 / 凭据文件读取 | Adapter 层加密存储（OS 密钥库/加密落库），仅 `describe()` 脱敏展示 |
| Base URL 配置 | 环境变量 | Adapter 配置项 + UI 表单 |
| Model ID 配置 | 环境变量 | Adapter 配置项 + UI 表单 |
| 连接测试 | MISSING | `test_connection()` |
| 模型能力声明 | MISSING | Adapter `capabilities` |
| 工具调用适配 | 经 litellm 间接 | `complete_with_tools()`，差异收敛 Adapter |
| 流式输出 | MISSING | `stream()` |
| Token 统计 | 接口返回（见 token.usage 事件） | Adapter `usage()`，统一记账 |
| 成本记录 | 部分（token 事件） | Adapter 按模型单价记录成本 |
| 失败处理 | `ProviderError` | Adapter 统一重试/退避与错误分类 |
| 模型路由 | 环境变量级 | `ProviderRouter`（按任务/能力/成本路由） |

---

## 6. 最小必要改动策略

- **复用**：保留 `resolve_provider` / `ProviderConfig` / `litellm_model` 与 litellm 传输，作为 DeepSeek 默认链路；
- **扩展**：新增 `ProviderAdapter` 基类与各供应商 Adapter，`ProviderConfig` 扩展为可持久化配置；
- **切换**：Orchestrator / Agent 通过统一 Adapter 调用，默认仍走既有 DeepSeek 链路，保证不破坏真实调用；
- **不引入**：不新增第二个模型客户端，不把供应商差异下沉到 Agent。

**验收项 9（切换已配置模型 Provider）**：当前为环境变量级切换，属 **PARTIAL**；完整多 Provider Adapter（UI 配置、Key 安全存储、连接测试、路由）在 P1 落地。

---

## 7. 安全与约束

- 密钥仅经环境变量/凭据文件读取，`describe()` 脱敏，不写入日志或证据；
- UI 不直接调用模型 API，模型调用经侧车 Harness → Provider Adapter；
- 未使用 Mock 冒充真实模型；真实调用失败如实呈现；
- 不破坏既有数据库与数据、不修改版本号、不发布。

---

## 8. 验收项

| # | 验收项 | 状态 | 依据 |
| --- | --- | --- | --- |
| 3 | 对话真实调用模型 | **PARTIAL** | 真实 HTTP 调用 DeepSeek 已验证（命中真实端点并返回真实 401）；有效响应受无效 Key 阻断，有效 Key 场景见 RC1 证据 |
| 9 | 可以切换已配置的模型 Provider | **PARTIAL** | 环境变量级 Provider 切换可用；完整多 Provider Adapter（UI/Key 存储/连接测试/路由）为 P1 计划，本轮未重写 |

> 说明：本环境当前未设置有效 DeepSeek API Key（实测真实 401）。为遵守“不使用 Mock 冒充真实模型”的约束，未对模型调用做任何 mock；Provider 调用链按真实实现验证，失败亦按真实错误如实呈现。有效 Key 下的真实调用已由 RC1 验收证据佐证。
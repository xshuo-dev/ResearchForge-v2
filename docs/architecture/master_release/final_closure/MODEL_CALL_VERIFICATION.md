# RC21-F5 — 真实模型调用核验

日期：2026-12-01
结论：**NOT VERIFIED / BLOCKED（未授权付费调用）**；本轮**未发起任何模型请求**

---

## 1. 凭据状态（只记录存在性，不输出值）

| 变量 | 状态 |
|---|---|
| `DEEPSEEK_API_KEY` | **UNSET** |
| `ARK_API_KEY` | SET（长度 46，付费端点，未获调用授权） |
| `OPENAI_API_KEY` | UNSET |
| `ANTHROPIC_API_KEY` | UNSET |
| `DASHSCOPE_API_KEY` | UNSET |
| `ZHIPU_API_KEY` | UNSET |
| `BAILIAN_API_KEY` | UNSET |
| 持久化 provider 配置 | `%APPDATA%\com.researchforge.desktop\config.json` **不存在** |

检查命令（不打印值）：

```powershell
foreach($k in 'DEEPSEEK_API_KEY','ARK_API_KEY',...){
  $v=[Environment]::GetEnvironmentVariable($k)
  "$k : $(if([string]::IsNullOrEmpty($v)){'UNSET'}else{"SET(len=$($v.Length))"})"
}
```

## 2. 本轮执行范围

- 未调用 DeepSeek、ARK、OpenAI、Anthropic、DashScope、智谱或百炼；
- 未产生任何 token 消耗或费用；
- 未修改 Provider Gateway、模型配置或环境变量；
- 未伪造请求 id、token 数、延迟或响应内容。

## 3. 已具备的能力（离线验证）

以下均为真实代码与单元测试，不依赖外部网络：

| 能力 | 证据 |
|---|---|
| Provider 解析优先级（env → 存储配置 → DSH 回退） | `runtime/llm_provider.py`、`runtime/sidecar/server.py::_provider_factory` |
| 密钥脱敏（仅 `keyPresent` / `keyPrefix`） | 单测覆盖，响应不含明文 |
| 预算与成本台账 | `runtime/costguard/*`、`budget_ledger` |
| 请求审计与 token 记账 | `RequestAuditor`、`llm_call_log` |
| 路由/超时/重试配置 | provider 单测 |

全量回归中 provider/costguard/budget/model 相关用例通过（包含在 963 passed 内）。

## 4. 为什么仍是 NOT VERIFIED

“网关实现正确”与“真实模型可用”是两件事。没有一次带授权的真实请求，就无法证明：

- 端点与模型标识匹配；
- 真实 token 计数与计费；
- 超时、限流、故障切换的真实行为；
- 模型输出的学术判断质量。

因此本文件不将任何模型能力标记为 PASS。

## 5. 关闭条件（需用户明确授权）

1. 指定供应商与模型（例如 `deepseek-chat`）；
2. 批准一次有界调用（固定 prompt，最大 token 上限）；
3. 执行后记录：供应商、模型、请求 id、输入/输出 token、耗时、成本、响应哈希；
4. 不记录 API Key。

完成上述步骤后，可把“真实模型调用”从 BLOCKED 改为 PASS；在此之前所有报告保持现状。

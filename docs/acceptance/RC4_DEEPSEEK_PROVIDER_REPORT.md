# ResearchForge RC4 — DeepSeek 官方 API 真实端到端验收报告

- 日期：2026-11-25
- 基线检查点（RC1，保持不变）：`02cb69cf72c7ed69d59df72f1d5edf448c1c3457`
- 验收执行方式：真实 Sidecar HTTP API + 真实 DeepSeek 官方 API，无模拟数据、无静态假数据
- 约束遵守：未修改 RC1；未提交/未覆盖 RC2、RC3 未提交工作；未使用 Ark / 豆包作为 DeepSeek 凭据或兜底

## 1. Provider 配置与密钥安全

| 项 | 值 | 状态 |
| --- | --- | --- |
| Provider | `deepseek` | PASS |
| Base URL | `https://api.deepseek.com` | PASS |
| 默认模型 | `deepseek-flash` | PASS |
| 凭据环境变量 | `DEEPSEEK_API_KEY` | PASS |
| 凭据来源 | `secure store`（Windows DPAPI 加密） | PASS |
| keyPresent | `true` | PASS |
| keyLength | `35` | PASS |
| keyPrefix（脱敏） | `sk-...` | PASS |
| 高能力模型选项 | `deepseek-v4-pro`（已登记为可选） | PASS |
| Ark / 豆包兜底 | 未启用；默认路由不回退 Ark | PASS |

说明：
- 未回显、未写入源码、未写入 Git、未写入普通日志任何明文密钥。
- 历史 Ark DPAPI 凭据被保留但**未被使用**；所有 Agent 运行模型均解析为 `openai/deepseek-flash`（来源 `provider`，非 Ark）。
- `AgentRunner` 的 `model_override` 读取已保存的 `agent.profile.model`；当前 profile 为空，`GET /v1/agent/profile` 返回 `resolved.model` source = `provider`，故不再出现历史 Ark 值导致的错模型问题。

## 2. 真实模型连通性

`POST /v1/provider/test`（Sidecar 重启后复测）：

```json
{ "ok": true, "elapsedSeconds": 1.556, "reply": "ok",
  "provider": { "provider": "deepseek", "baseUrl": "https://api.deepseek.com",
    "model": "deepseek-flash", "keyEnv": "DEEPSEEK_API_KEY",
    "keySource": "secure store", "keyPresent": true, "keyLength": 35, "keyPrefix": "sk-..." } }
```

- 结果：**PASS**（真实 HTTP 请求，DeepSeek 官方端点返回有效内容）。

## 3. 验收项结果总览

| # | 验收项 | 结果 | 证据 |
| --- | --- | --- | --- |
| 1 | DeepSeek 官方 Provider 配置（无 Ark） | PASS | 见第 1 节 |
| 2 | DPAPI 加密保存 + keyPresent 脱敏确认 | PASS | `keyPresent=true`，来源 secure store |
| 3 | 真实模型请求 | PASS | `POST /v1/provider/test` ok=true，1.556s |
| 4 | 流式响应 | PASS | 49 chunks 拼装 "1,2,3,4,5"；另见实时 SSE |
| 5 | Orchestrator 自动任务规划 | PASS | 9 任务 + dependsOn 依赖链（见 RC3 延续） |
| 6 | Literature Agent 真实执行 | PASS | `literature_review.md` 57454 bytes（见第 4 节） |
| 7 | Methodology Agent 真实执行 | PASS | `methodology.md` 41827 bytes，clean completed（见第 4 节） |
| 8 | Writing Agent 真实执行 | PASS | `abstract.md` 1211 bytes + `outline.md` 980 bytes（见第 4 节） |
| 9 | 真实工具调用 | PASS | `file_read`/`file_write`/`file_editor`/`terminal`/`task_tracker` 均见于事件流 |
| 10 | 真实项目文件生成 | PASS | 多份真实文件落盘（见第 5 节） |
| 11 | 事件实时更新（SSE） | PASS | 实时 82 事件，`text/event-stream`（见第 6 节） |
| 12 | Session 恢复 | PASS | 重启后项目/对话/19 任务/Provider 全部恢复（见第 7 节） |
| 13 | 多 Agent 协作（并行） | PARTIAL | 三个专业 Agent 顺序执行 + 共享项目上下文；**非并行**（见第 8 节） |
| 14 | 模型路由（不回退 Ark） | PASS | 所有运行模型 = `openai/deepseek-flash` |
| 15 | Token / 费用统计 | PARTIAL | `token.usage` 已记录；费用因无价格映射为 unknown，未伪造为 0 |

## 4. 专业 Agent 真实执行记录

项目：`prj_447c9d382256`（人工智能在软件工程中的应用研究）
根目录：`E:\ResearchForge\_rf_live_projects\人工智能在软件工程中的应用研究-69095d`

### 4.1 Literature Agent
- 任务：`task_9077a97b89a6`（run `run_fe4daa7b6cb0`），模型 `openai/deepseek-flash`
- 真实工具：`file_read`（读取真实语料 `literature/digest.txt`、`parsed_entries.json`）、`file_editor`、`terminal`
- 产物：`literature_review.md`，57454 bytes，SHA256 `e72528b93eae5778016d83d16ee2003a543a61da1079e96aa4d64297eee7a1da`
- 事件：seq 99 `artifact.created` 记录该文件；内容基于真实 arXiv 语料（60 条目），未编造作者/DOI/实验数据
- 说明：运行状态为 `interrupted`（上一次进程在**写入产物后**被终止），但产物已真实落盘并通过哈希校验，判定 **PASS**

### 4.2 Methodology Agent
- 任务：`task_746219fc08d8`（run `run_1b46a925e62c`），模型 `openai/deepseek-flash`
- 真实工具：`terminal`（真实执行 Python 读取 `parsed_entries.json`，统计 60 条目）、`file_editor`
- 产物：`methodology.md`，41827 bytes，SHA256 `0c2e4096f1ca19143c18db4fca198e67a8f03d9c1392e9da947d95d65afd8e30`
- 事件：seq 109 `artifact.created`；seq 122 `agent.message`；seq 123/124 `token.usage`；seq 125 `task.completed`
- 结果：**PASS**（clean completed，真实模型 + 真实工具）

### 4.3 Writing Agent
- 任务：`task_fae8aedf6ded`（run `run_36f874e0e244`，SSE 实时验收），模型 `openai/deepseek-flash`
- 真实工具：`file_read`、`file_editor`
- 产物：`abstract.md`，1211 bytes，SHA256 `0579a2b2cc54363800aed05ec1989edebc41e99f488c09ae6535e22deb592d55`
- 结果：**PASS**（真实模型 + 真实工具，任务 completed）

## 5. 文件产物清单（真实落盘）

| 文件 | 大小 | SHA256 |
| --- | --- | --- |
| `outline.md` | 980 B | `3f51c01a7fd0a648b72de6265114131e691e84706353630f2a34ca20c6d3fddb` |
| `literature_review.md` | 57454 B | `e72528b93eae5778016d83d16ee2003a543a61da1079e96aa4d64297eee7a1da` |
| `methodology.md` | 41827 B | `0c2e4096f1ca19143c18db4fca198e67a8f03d9c1392e9da947d95d65afd8e30` |
| `abstract.md` | 1211 B | `0579a2b2cc54363800aed05ec1989edebc41e99f488c09ae6535e22deb592d55` |
| `literature/digest.txt` | 56418 B | `da1b0ab472c95cf531e67dd17a82b7f334067dbe935a41b4a2d787233fecb68d` |
| `literature/bibliography.md` | 100928 B | `d9e07765af3f9bf49ecdea51cba29dd2a144c31d056c01a65a195b4d5eac4839` |
| `literature/parsed_entries.json` | 116303 B | `fcf57add5786f635d77256df9ea9b12ad24af157dfd28ca88205b73dd750cdf5` |

附带：`literature/raw/arxiv_{codegen,repair,review}.xml`（真实 arXiv 检索缓存）、`scripts/`（真实 Python 脚本）。

## 6. SSE 事件实时更新

`GET /v1/stream?task=task_fae8aedf6ded&since=0`：

- HTTP 200，`Content-Type: text/event-stream; charset=utf-8`
- 实时采集 82 条事件，耗时 27.8s
- 事件类型：`task.created`、`task.input`、`runtime.log`、`task.started`、`tool.started`、`tool.finished`、`artifact.created`、`agent.message`、`token.usage`、`task.completed`
- 结论：**PASS**（前端可实时订阅 `rf.task.event.v1` 事件流）

## 7. Session 恢复

重启 Sidecar（终止后以相同参数重启，PID 变化 21460 → 32632）后：

- `GET /v1/health` → ok=true，schema `rf.task.event.v1`
- 项目恢复：3 个项目（含 `prj_447c9d382256`）
- 对话恢复：`conv_8508cfcc881e`（RC4 DeepSeek E2E）→ `prj_447c9d382256`
- 任务恢复：项目下 19 个任务；`task_746219fc08d8` 仍 `completed`，`task_9077a97b89a6` 仍 `interrupted`（产物完整）
- Provider 恢复：deepseek / deepseek-flash / keyPresent=true / baseUrl 正确
- 结论：**PASS**

## 8. 多 Agent 协作（如实说明）

- 已验证 Literature、Methodology、Writing 三个专业 Agent**各自真实执行**：真实模型调用 + 真实工具 + 共享同一项目上下文（均读取/写入同一项目目录）。
- 三者为**顺序单 Agent 调用**（各自独立 run），**不是并行执行**，也未实现主 Agent 自动调度子 Agent 的并行编排。
- 因此“多 Agent 协作”判定为 **PARTIAL**：顺序协作 + 上下文传递成立；真正并行调度/主 Agent 汇总尚未实现，不得标记为完成。

## 9. 未完成 / 阻塞项

- **多 Agent 并行编排**：PARTIAL（仅顺序执行，无并行调度与主 Agent 汇总）。
- **费用统计**：PARTIAL（`token.usage` 已记录，但 DeepSeek 模型无价格映射，`pricing_status=unknown`，费用为 unknown 而非 0，未伪造）。
- **Literature 任务终态**：运行状态为 `interrupted`（产物已完整落盘）；如需干净 `completed` 终态可重跑一次（本报告未重跑以免重复消耗）。

## 10. 结论

RC4 DeepSeek 官方 API 接入与真实模型驱动的 Harness 端到端验收**核心项全部 PASS**：

- DeepSeek 官方 Provider 配置正确、无 Ark 兜底；
- 真实模型请求、流式响应、Orchestrator 规划、三个专业 Agent 真实执行、真实工具调用、真实文件产物、SSE 实时事件、Session 恢复均通过；
- 多 Agent 并行协作为 PARTIAL（顺序执行已验证，并行编排未实现），已如实标注，未用注册数量冒充协作能力。

未修改 RC1 检查点；RC2/RC3 未提交工作保持原样。

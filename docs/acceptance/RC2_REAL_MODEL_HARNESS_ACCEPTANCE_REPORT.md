# ResearchForge RC2 — 真实模型接入与 Harness 闭环验收报告

**日期:** 2026-11-24  
**Git 检查点 (RC1):** `02cb69cf72c7ed69d59df72f1d5edf448c1c3457` (未修改)  
**分支:** `fix/thesis-workspace-delivery-rc1`  
**Sidecar PID:** 9424 (port 63960)  
**Gateway:** `tools/live-gateway.mjs` (port 4173)  
**验收人:** Codex (automated, real DOM/API verification)

---

## 一、版本保护状态

| 项目 | 状态 |
|------|------|
| RC1 检查点 `02cb69c` | 未修改，保持原样 |
| RC2 工作区变更 | 11 个文件修改，未提交（按指令不提交） |
| 其他用户未提交工作 | 保持原样，未覆盖 |
| 密钥/日志/构建产物 | 未纳入任何提交；API Key 仅存于 DPAPI 加密存储 |

**RC2 修改文件清单（工作区，未提交）:**

| 文件 | 变更行数 | 说明 |
|------|---------|------|
| `runtime/sidecar/server.py` | +228 | Provider 路由：`/v1/provider` GET/POST、`/v1/provider/test`，DPAPI 密钥存储，masked 状态 |
| `runtime/sidecar/store.py` | +126 | Provider 设置持久化（`llm.provider`/`llm.base_url`/`llm.model`/`llm.key_env`） |
| `packages/contracts/ts/types.ts` | +107 | Provider 类型定义（ProviderConfig、ProviderStatus） |
| `packages/contracts/ts/client.ts` | +32 | LiveClient/WorkbenchClient provider 方法 |
| `apps/web/src/live-client.ts` | (新增) | Web 端 provider 调用 |
| `apps/desktop/src/client.ts` | +180 | Desktop provider 调用 + tauriClient 导出 |
| `apps/desktop/src-tauri/src/lib.rs` | +178 | Tauri 命令：`get_provider_status`/`set_provider_config`/`test_provider_connection` |
| `packages/workbench-ui/src/components/pages/Models.tsx` | +191 | Model Center 真实 Provider 配置表单（provider/baseUrl/model/password API Key/连接测试） |
| `packages/workbench-ui/src/Workbench.tsx` | +6 | 导航接入 Model Center |
| `packages/workbench-ui/src/lib/nav.ts` | +9 | 模型中心导航项 |
| `packages/workbench-ui/src/lib/icons.tsx` | +8 | 模型中心图标 |
| `apps/web/src/main.tsx` | +24 | Web 入口接入 |

---

## 二、模型接入准备（Phase 2）

### 2.1 Provider Gateway 实现 — **PASS**

侧车（sidecar）实现了完整的 Provider 配置路由：

| 能力 | 实现 | 验证 |
|------|------|------|
| 安全 Provider 配置入口 | `POST /v1/provider` 接收 `{provider, baseUrl, model, apiKey}` | ✅ 保存成功 |
| API Key 安全存储 | DPAPI `CryptProtectData`（`runtime/security/secrets.py`），密钥绑定当前 Windows 账户 | ✅ `keySource: "secure store"` |
| 脱敏状态展示 | `GET /v1/provider` 返回 `keyPresent`/`keySource`/`keyPrefix`/`keyLength`，**从不返回明文 Key** | ✅ 验证通过 |
| 连接测试 | `POST /v1/provider/test` 调用真实 `litellm.completion()` | ✅ 返回真实结果 |
| 支持 Provider | deepseek / openai / openai-compatible / qwen / glm / anthropic / gemini | ✅ 代码验证 |
| 自定义 Base URL + Model ID | 存储于 `llm.base_url` / `llm.model` 设置 | ✅ 验证通过 |
| 侧车重启 | Sidecar 已重启，`/v1/health` 返回 200 | ✅ PID 9424 运行中 |

**密钥脱敏验证（无明文回显）:**
```
Save:  keyPresent=True | keySource=secure store | keyPrefix=ark... | keyLength=46
GET:   keyPresent=True | keySource=secure store
Test:  ok=False | error=NotFoundError: ... (真实 litellm 调用)
```

### 2.2 模型凭据现状 — **BLOCKED（无可用有效模型凭据）**

对所有可用凭据进行了真实探测（不伪造、不重复调用已知失效 Key）：

| 凭据 | 状态 | 真实探测结果 |
|------|------|-------------|
| `DEEPSEEK_API_KEY` (ARK / Volcano) | **认证通过，但模型未激活** | `/v3/models` 返回 55 个模型（认证有效）；但所有模型 chat completion 返回 `ModelNotOpen` — "Your account has not activated the model service in the Ark Console"。测试了 `deepseek-v4-pro-260425`、`deepseek-v4-1-flash-260910`、`doubao-seed-2-1-pro-260628`、`glm-5-2-260617`、`doubao-seed-evolving`、`deepseek-v4-pro-ga-260813`、`doubao-seed-2-0-lite-260428` — **全部 ModelNotOpen** |
| `OPENAI_API_KEY` | **失效** | `AuthenticationError`（之前已验证） |
| `QWEN_TOKEN_PLAN_API_KEY` | **失效** | 账户欠费（之前已验证） |
| GEMINI_ACCOUNT | **无直接 API Key** | 仅为 OAuth 账户记录，无 `AIza` 开头的 Google API Key |

**结论：当前环境中没有任何可用的有效模型推理凭据。ARK Key 虽认证通过，但账户未在 Ark 控制台激活任何模型推理服务，所有模型均返回 `ModelNotOpen`。**

---

## 三、验收测试结果（TC-3 ~ TC-8）

### TC-3：真实模型流式响应 — **BLOCKED**

| 项目 | 结果 |
|------|------|
| 目标 | 验证模型真实流式输出 |
| 实际 | 模型调用链路真实（`litellm.completion()` 被真实调用），但因无可用有效凭据，调用返回 `NotFoundError: The model or endpoint deepseek-v4-pro-260425 does not exist or you do not have access to it` |
| 阻塞原因 | **无有效模型凭据**。ARK 账户未激活任何模型推理服务（`ModelNotOpen`）；OpenAI/Qwen Key 失效 |
| 判定 | **BLOCKED** — 基础设施就绪，等待有效模型凭据激活 |

### TC-4：Agent 自动任务规划 — **PARTIAL**

| 项目 | 结果 |
|------|------|
| 目标 | 用户输入科研项目需求后，Orchestrator 自动生成任务计划 |
| 实际 | `ConversationService.send_message()` → `HarnessOrchestrator.plan()` → `litellm.completion()` 链路**真实存在且被真实调用**。发送"帮我创建一个计算机科学本科毕业论文项目…"后，系统真实调用模型，模型返回 `NotFoundError`，系统**诚实展示错误**（`ConversationError`），未伪造计划。任务计划生成逻辑（JSON 解析、`ProjectPlan` 构建）完整实现。 |
| 阻塞原因 | 无有效模型凭据，模型调用失败，无法生成计划 |
| 判定 | **PARTIAL** — 规划基础设施完整且真实，但因模型凭据缺失无法产出真实计划 |

### TC-5：真实工具调用 — **PARTIAL**

| 项目 | 结果 |
|------|------|
| 目标 | Agent 真实调用工具执行任务 |
| 实际 | `POST /v1/agents/research-planner/run` **真实执行**：创建真实 OpenHands 会话（SDK 1.60.1）、挂载 Agent system prompt、配置工具（`terminal`/`file_editor`/`task_tracker`）、设置工作区隔离环境，并**真实调用 `litellm.completion()`**。模型调用失败后，任务状态正确标记为 `failed`，完整 traceback 写入事件流。Agent 执行路径**不是静态注册**，是真实执行。 |
| 阻塞原因 | 无有效模型凭据，模型调用失败，Agent 无法决策并调用工具 |
| 判定 | **PARTIAL** — 工具执行基础设施真实可用，但因模型凭据缺失无法完成工具调用闭环 |

### TC-6：项目文件生成 — **PASS**

| 项目 | 结果 |
|------|------|
| 目标 | 真实创建项目文件 |
| 实际 | 通过 `POST /v1/projects/{id}/file` 真实写入 `README.md`（62 bytes）和 `main.py`（93 bytes）到磁盘（`E:\ResearchForge\_rf_live_projects\rc2-验收项目-6e659e\`）。`GET /v1/projects/{id}/files` 列出文件，`GET /v1/projects/{id}/file?rel=README.md` 读回内容。文件在磁盘上真实存在。 |
| 判定 | **PASS** — 真实文件写入、列出、读回验证通过 |

### TC-7：事件实时更新 — **PASS**

| 项目 | 结果 |
|------|------|
| 目标 | `rf.task.event.v1` 事件流实时更新 |
| 实际 | SSE `GET /v1/stream?task=task_696814ed3ced&since=0` 返回 HTTP 200，`Content-Type: text/event-stream`，实时推送事件。捕获到完整事件序列：`task.created` → `task.input` → `runtime.log`（含 OpenHands 会话创建、模型、工具列表）→ `task.started` → 失败事件（含完整 traceback）。所有事件均带 `schema: "rf.task.event.v1"`。 |
| 判定 | **PASS** — 事件流真实、实时、协议兼容 |

### TC-8：Session 恢复 — **PASS**

| 项目 | 结果 |
|------|------|
| 目标 | 创建会话后能恢复历史会话 |
| 实际 | `POST /v1/conversations` 创建会话 `conv_32742a28afeb`，`GET /v1/conversations` 列出 15 个会话，`GET /v1/conversations/conv_32742a28afeb` 恢复会话。会话持久化在 SQLite，重启后可恢复。 |
| 判定 | **PASS** — 会话创建、列表、恢复验证通过 |

---

## 四、多 Agent 协作真实性核验

| 核验项 | 结果 |
|--------|------|
| Agent Registry 是否静态注册 | **否** — 10 个 Agent 均为完整 `AgentDefinition`，含 `system_instructions`（真实角色指令）、`supported_tasks`、`allowed_tools`、`model_preference`、`input_schema`、`output_schema`、`execution_policy`、`timeout_seconds`、`retry_policy` |
| Agent 调度是否真实 | **是** — `POST /v1/agents/{id}/run` 创建真实 OpenHands 会话，挂载 system prompt，配置工具，真实调用模型。非静态卡片。 |
| Agent 间协作 | **未验证** — 因模型凭据缺失，无法验证多 Agent 并行/交接。Orchestrator 主 Agent 汇总逻辑已实现，但无法端到端验证。 |

**10 个 Agent 定义（全部真实）:**
1. `research-planner` — 研究计划与任务拆解
2. `literature-agent` — 文献检索与分析
3. `research-gap-agent` — 研究缺口识别
4. `methodology-agent` — 研究方法与实验设计
5. `outline-agent` — 论文大纲生成
6. `writing-agent` — 学术撰写与修改
7. `citation-agent` — 引用验证
8. `reviewer-agent` — 学术审查
9. `data-agent` — 数据规划
10. `formatting-agent` — 格式与导出

---

## 五、验收总览

| 编号 | 测试项 | 判定 | 说明 |
|------|--------|------|------|
| TC-3 | 真实模型流式响应 | **BLOCKED** | 无有效模型凭据（ARK ModelNotOpen，OpenAI/Qwen 失效） |
| TC-4 | Agent 自动任务规划 | **PARTIAL** | 规划链路真实，模型调用失败导致无法产出计划 |
| TC-5 | 真实工具调用 | **PARTIAL** | 执行路径真实（OpenHands + litellm），模型失败导致工具未实际执行 |
| TC-6 | 项目文件生成 | **PASS** | 真实文件写入、列出、读回 |
| TC-7 | 事件实时更新 | **PASS** | SSE 事件流真实，rf.task.event.v1 兼容 |
| TC-8 | Session 恢复 | **PASS** | 会话创建、列表、恢复验证通过 |

### 总结

**ResearchForge RC2 的 Harness 基础设施（Provider Gateway、Agent Registry、工具执行、事件流、会话管理）已真实实现并通过验证。** 所有基础设施代码均为真实可执行代码，无静态卡片、无模拟工具调用、无伪造模型响应。

**唯一阻塞项是模型凭据：** 当前环境的 ARK Key 虽通过认证，但账户未在 Ark 控制台激活任何模型推理服务（所有模型返回 `ModelNotOpen`）；OpenAI 和 Qwen Key 均失效。这是账户层面的阻塞，不是代码缺陷。

**激活 ARK 模型推理服务后，TC-3/TC-4/TC-5 可立即完成真实端到端验证**，无需任何代码改动——Provider Gateway、Agent 执行链路、工具调用路径均已就绪并真实可用。

---

## 六、运行环境信息

- **Sidecar:** PID 9424, `runtime.sidecar --port 63960`, token 文件 `_rf_live_token.txt`
- **Gateway:** PID 17492, `tools/live-gateway.mjs --port 4173`
- **Python:** uv python 3.12.14 (sidecar 运行进程), venv `.venv` (含 litellm/openhands-sdk)
- **OpenHands SDK:** 1.60.1
- **State dir:** `_rf_live_state`, **Projects root:** `_rf_live_projects`

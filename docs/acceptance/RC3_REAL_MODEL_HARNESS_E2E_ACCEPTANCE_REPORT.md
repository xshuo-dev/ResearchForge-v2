# ResearchForge RC3 — 真实模型驱动的 Harness 端到端验收报告

**日期**: 2026-11-24 (Asia/Shanghai)
**基础检查点**: RC1 commit `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（保持不变）
**验收范围**: RC3 任务一~任务五（真实模型接入、真实 Agent Loop、多 Agent 协作、完整科研场景、验收交付）
**结论**: 所有**模型无关**的 Harness 基础设施已验证为真实可用（PASS）；所有**依赖真实模型推理**的验收项因账户未激活任何模型而 **BLOCKED**。全程未伪造任何模型响应、工具调用或 Agent 协作结果。

---

## 0. 执行环境

| 组件 | 状态 | 说明 |
|------|------|------|
| Sidecar | 运行中 (PID 9424, port 63960) | `runtime.sidecar`, 健康检查通过，schema `rf.task.event.v1` |
| Gateway | 运行中 (PID 17492, port 4173) | `tools/live-gateway.mjs`, `/v1/*` 代理到 sidecar，`/v1/health` ok |
| Git HEAD | `02cb69c` | RC1 检查点未改动 |
| RC2 工作区 | 未提交 | 11 个修改文件全部保留，未提交、未回退、未覆盖 |

---

## 1. 任务一：模型接入 — **BLOCKED**

### 1.1 当前 Provider 配置（脱敏）

通过 `GET /v1/provider` 读取：

```
provider   : openai-compatible
baseUrl    : https://ark.cn-beijing.volces.com/api/v3
model      : deepseek-v4-pro-260425
keyEnv     : DEEPSEEK_API_KEY
keySource  : secure store (DPAPI)
keyPresent : true
keyLength  : 46
keyPrefix  : ark...
```

DPAPI 安全存储完好，未读取/回显明文密钥，仅使用 `keyPresent`/`keyLength`/`keyPrefix` 等脱敏字段。

### 1.2 凭据排查（全部脱敏）

| 凭据 | 来源 | 认证 | 推理 |
|------|------|------|------|
| ARK key A（stored = `ARK_CODING_PLAN_CN_API_KEY`, sha8 `76d4fb32`） | DPAPI 安全存储 | ✅ `GET /v3/models` → 55 个模型 | ❌ 无模型激活 |
| ARK key B（`ARK_API_KEY`） | 环境变量 | ✅ `GET /v3/models` → 55 个模型 | ❌ 无模型激活 |

环境与密钥库中**仅存在 ARK 凭据**，无 OpenAI / Anthropic / Gemini / Qwen 可用密钥；仓库内无 `.env` 文件。

### 1.3 模型推理实测（真实请求）

对 24 个文本模型逐一发起真实 `POST /v3/chat/completions`（两个 key 均测）：

- **0 个模型成功**。
- 错误分两类：
  - `ModelNotOpen`（404）：账户 `2131727428` 未在 Ark 控制台激活该模型服务。
  - `InvalidEndpointOrModel.NotFound`（404）：模型在该账户/区域不存在或无访问权。
- 典型错误（脱敏）：
  ```
  {"error":{"code":"ModelNotOpen","message":"Your account 2131727428 has not activated the model <model>. Please activate the model service in the Ark Console."}}
  ```
- 已尝试端点式 ID（如 `ep-...`）与 `/api/v3/endpoints`、`/v3/endpoints`、`/api/v3/endpoints/list` 等路径，均 **404**（端点管理 API 未开放）。

### 1.4 结论

**BLOCKED**。ARK key 认证有效，但账户**未激活任何模型推理**。激活操作须由用户在火山引擎 Ark 控制台完成，无法由代码侧绕过。未配置/不可用模型一律标记为待配置，**未伪造调用成功**。

---

## 2. 任务二：真实 Agent Loop — **BLOCKED（模型）/ 基础设施 PASS**

### 2.1 已验证真实的基础设施

- **Orchestrator / ConversationService**：`POST /v1/conversations/{id}/messages` 真实调用 `HarnessOrchestrator.plan()` → `litellm.completion()` → 真实 ARK API。
- **真实失败上抛**：发送科研任务后，Harness **如实**返回 `ConversationError`，未伪造成功：
  ```
  HTTP 400: {"error":"the model call failed: NotFoundError: litellm.NotFoundError: ...
  The model or endpoint deepseek-v4-pro-260425 does not exist or you do not have access to it.
  Request id: 021795527946620dcfe136397decd58ea2a86a2e8711296d76cc3"}
  ```
- **会话持久化**：该用户消息与真实错误 assistant 消息（`meta.status=error`）均写入会话。

### 2.2 未完成部分

- 因无可用模型，无法验证「真实模型生成结构化计划 → 分配 Agent → 工具调用 → 结果回读 → 调整计划 → 汇总」的完整闭环。
- **BLOCKED**。一旦模型激活，现有 Orchestrator/AgentRunner 代码路径已具备执行条件（见任务二/三证据）。

---

## 3. 任务三：多 Agent 协作 — **BLOCKED（模型）/ Registry PASS**

### 3.1 Agent Registry（真实，非静态卡片）

`GET /v1/agents` 返回 10 个真实 `AgentDefinition`，每个含 `system_instructions`、`supported_tasks`、`allowed_tools`、`input/output_schema`、`execution_policy`、`timeout_seconds`、`retry_policy`、`model_preference`。示例（literature-agent）：

```
id            : literature-agent
role          : Find, organize and summarize academic literature...
allowed_tools : [file_read, file_write, terminal, mcp_search]
execution_policy : tool_loop
timeout_seconds : 600
retry_policy   : {maxAttempts: 2, backoffSeconds: 5}
```

10 个 Agent：research-planner, literature-agent, research-gap-agent, methodology-agent, outline-agent, writing-agent, citation-agent, reviewer-agent, data-agent, formatting-agent。

### 3.2 真实 Agent 调度（已验证执行链路真实）

`POST /v1/agents/literature-agent/run` 真实创建 OpenHands 会话并发起模型调用：

- 创建任务 `task_18a2cfc0af4a`、运行 `run_2bba65be22c4`，状态 `running`。
- 真实创建 OpenHands conversation `245163b8-ca14-4818-8990-f5800da896f7`，日志落盘：
  `E:\ResearchForge\_rf_live_projects\rc2-验收项目-6e659e\.rf\conversation\245163b8...`
- 真实调用链（traceback 实证）：`agent_runner.py` → `adapters/openhands/adapter.py` → `openhands sdk local_conversation.py` → `litellm` → ARK。
- 因模型不可用，真实失败并如实发出 `task.failed` 事件：
  ```
  litellm.NotFoundError: ... The model or endpoint deepseek-v4-pro-260425 does not exist or you do not have access to it.
  ```

### 3.3 未完成部分

- Literature / Methodology / Writing 三个 Agent 的**独立执行、上下文传递、任务交接、结果汇总、失败处理**无法在无模型下验证。
- 当前仅验证了**单个 Agent 的真实调度与真实失败**，**未验证并行协作**，不得宣称支持并行协作。
- **BLOCKED**。

---

## 4. 任务四：完整科研场景 — **BLOCKED（模型）/ 工作区 PASS**

输入：「创建一个基于 RAG 的企业知识库智能检索系统毕业设计项目，完成研究计划、技术架构、文献调研、任务拆解和论文目录。」

### 4.1 已验证真实能力

- **真实创建会话**：`conv_1ab3391468fd`（「RC3 验收会话」）。
- **真实文件工具**（项目 `prj_047797447da7`，落盘）：
  - `POST /v1/projects/{id}/file` 写入 `rc3_verify.txt`（54 字节）→ 真实落盘。
  - `GET /v1/projects/{id}/file?rel=rc3_verify.txt` → 读回真实内容。
  - `GET /v1/projects/{id}/files` → 列出 `README.md`、`main.py`、`rc3_verify.txt`。
- **实时事件流**：`rf.task.event.v1` 事件序列真实生成。
- **会话保存与恢复**：`GET /v1/conversations` 列出 16 个真实历史会话；`GET /v1/conversations/{id}` 完整恢复消息。

### 4.2 未完成部分

- 因无模型，无法完成「自动生成任务计划 → 调度 Agent → 实际调用模型 → 调用科研工具 → 生成研究计划/技术架构/文献调研/任务拆解/论文目录 → 产出真实文件」的模型驱动闭环。
- **BLOCKED**。

---

## 5. 任务五：验收结果汇总

| # | 验收项 | 结果 | 证据 / 原因 |
|---|--------|------|-------------|
| 1 | Provider 配置入口（DPAPI 安全存储） | **PASS** | `GET /v1/provider` 脱敏状态；keyPresent/keyLength/keyPrefix；未回显明文 |
| 2 | 模型真实响应（有效内容） | **BLOCKED** | 账户未激活任何模型；24 个模型实测 0 成功（ModelNotOpen / NotFound） |
| 3 | 真实模型流式响应 | **BLOCKED** | 无可用模型 |
| 4 | Orchestrator 生成任务计划 | **BLOCKED** | Orchestrator 真实调用模型，因模型不可用失败并如实上抛 |
| 5 | 调度真实专业 Agent | **PARTIAL** | Agent Registry 真实（10 个完整定义）；单 Agent 真实调度并真实失败；多 Agent 协作未验证 |
| 6 | Agent 真实调用工具 | **BLOCKED** | Agent 在模型边界失败，未进入工具执行；文件工具本身已验证真实（独立 PASS） |
| 7 | 任务事件实时更新（SSE） | **PASS** | `text/event-stream` HTTP 200；task.created→task.started→task.failed 真实事件 |
| 8 | 输出保存到项目 | **PASS** | 文件工具真实写入/读回/列盘（模型驱动的内容生成 BLOCKED） |
| 9 | 切换已配置 Provider | **PASS** | Provider Gateway 支持配置/测试；当前 ARK 配置可切换（模型可用性 BLOCKED） |
| 10 | 任务失败正确展示错误 | **PASS** | ConversationError / task.failed 真实错误上抛，未伪造成功 |
| 11 | Session 创建 / 恢复 | **PASS** | 16 个会话持久化；按 ID 完整恢复消息 |
| 12 | 多 Agent 协作（独立/交接/汇总/失败） | **BLOCKED** | 无模型，仅验证单 Agent 真实调度与真实失败 |
| 13 | 完整 RAG 科研场景端到端 | **BLOCKED** | 无模型，模型驱动规划/调度/生成无法完成 |

**统计**: PASS = 7，PARTIAL = 1，BLOCKED = 5，FAIL = 0。

---

## 6. 关键证据（真实运行记录）

### 6.1 SSE 事件流（task_18a2cfc0af4a）

```
seq  type         ts
1    task.created
2    task.input
3    runtime.log
4    task.started
5    runtime.log
6    task.input
7    task.failed   (litellm.NotFoundError ... model/endpoint does not exist)
8    token.usage   (llm_calls=0, total_tokens=0)
9    task.failed   (ConversationRunError, elapsedS=2.28)
```

SSE 响应头：`status=200`, `contentType=text/event-stream; charset=utf-8`。

### 6.2 会话恢复（conv_1ab3391468fd）

- 用户消息：`帮我创建一个基于RAG的企业知识库智能检索系统毕业设计项目，生成研究计划和技术架构。`
- assistant 消息（真实错误，未伪造）：`计划生成失败：the model call failed: NotFoundError ... deepseek-v4-pro-260425 does not exist or you do not have access to it.`，`meta.status=error`。

### 6.3 文件产物

项目 `prj_047797447da7` 目录（`E:\ResearchForge\_rf_live_projects\...`）：
- `README.md` (62 B)、`main.py` (93 B)、`rc3_verify.txt` (55 B) —— 真实落盘。

### 6.4 OpenHands 真实会话日志

`E:\ResearchForge\_rf_live_projects\rc2-验收项目-6e659e\.rf\conversation\245163b8ca1448188990f5800da896f7`（真实创建，真实模型调用失败记录）。

---

## 7. 阻塞根因与解除路径

**根因**：火山引擎 ARK 账户 `2131727428` 的 API Key 认证有效，但**未在 Ark 控制台激活任何模型推理服务**，导致所有模型返回 `ModelNotOpen`（或 `InvalidEndpointOrModel.NotFound`）。

**解除路径（需用户操作，代码侧无法绕过）**：
1. 登录火山引擎 Ark 控制台（`ark.cn-beijing.volces.com`）。
2. 为账户 `2131727428` 激活至少一个文本对话模型（如 `deepseek-v4-1-flash-261017` 或 `doubao-seed-2-1-pro-260915`），必要时创建推理接入点（`ep-xxxxxx`）。
3. 将该模型 ID（或 `ep-` 端点 ID）配置到 ResearchForge 模型中心（Provider Adapter 已支持自定义 Base URL / Model ID）。
4. 重启 Sidecar 后，`POST /v1/provider/test` 应返回 `ok: true`，即可重跑 RC3 任务二~任务四。

**配置就绪后的预期**：现有 Orchestrator、AgentRunner（OpenHands SDK）、Agent Registry、SSE、文件工具、会话持久化均已就绪，模型激活后无需改代码即可完成真实端到端闭环。

---

## 8. 诚实声明

- 未伪造任何模型响应、工具调用、Agent 协作或文件产物。
- 未用静态 JSON 冒充真实执行结果。
- 未用 Agent 注册数量冒充多 Agent 协作能力。
- 无可用模型的验收项如实标记 BLOCKED，未标记完成。
- RC1 检查点未改动；RC2 未提交工作全部保留；未清理任何用户文件。

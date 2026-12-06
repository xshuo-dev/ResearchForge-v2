# ResearchForge 2.0 Agent IDE — 真实端到端验收测试方案（RC2）

> 本方案定义 P4/P5 真实浏览器 + 真实执行器验收测试。**禁止使用无效密钥反复请求 API，禁止用模拟结果冒充成功。**
> 模型相关用例在未配置有效 API Key 时标记为 **BLOCKED**，不伪造通过。

## 0. 测试前置条件

| 项 | 要求 | 当前状态 |
|---|---|---|
| Gateway | `http://127.0.0.1:4173` 可达 | ✅ 运行中 (pid 17492) |
| Sidecar | `/v1/health` 可达，token 校验通过 | ✅ 运行中 (pid 33308) |
| Web 构建 | `apps/web/dist` 已构建 | ✅ 已构建 |
| 有效模型 Key | `DEEPSEEK_API_KEY`（或 `RF_LLM_*` 覆盖）注入 sidecar 环境并重启 | ❌ 未注入，当前凭据回退 Key 无效 → 400 |

**密钥安全约定**：Key 仅通过环境变量注入 sidecar 启动进程，或写入 `~/.dsh/.credentials.yaml`（dev 回退）。
源码、Git、日志、前端均不存明文 Key；`ProviderConfig.describe()` 仅回显 `keyPresent/keyLength/keyPrefix`。

## 1. 测试用例设计

### TC-1 创建新会话
- 步骤：打开 `/live` → 点击「新建对话」→ 左栏历史出现新条目
- 断言：`.rf-conv-item` 数量增加；Composer 仍在
- 依赖：无模型 → **可测**
- 预期：**PASS**

### TC-2 发送自然语言任务
- 步骤：Composer 输入任务 → 点击发送 → 用户消息渲染 → 创建会话请求发出
- 断言：`.rf-conv-msg--user` 出现；POST `/v1/conversations` 发生
- 依赖：会话创建无需模型；消息发送触发模型 → 模型部分 **BLOCKED**
- 预期：用户消息 + 会话创建 **PASS**；模型响应 **BLOCKED**

### TC-3 真实模型流式响应
- 步骤：配置有效 Key 重启 sidecar → 发送任务 → 监听 SSE `/v1/stream`
- 断言：收到 `agent.message.delta` 流式增量；无 400
- 依赖：有效 Key → **BLOCKED（当前 Key 无效，不反复重试）**
- 预期：**BLOCKED**

### TC-4 Agent 自动生成任务计划
- 步骤：发送「创建…毕业设计项目」→ Orchestrator 生成计划 → 计划卡片「研究计划」出现 → 确认创建
- 断言：`.rf-conv-plan-fields` 出现；`confirmConversationPlan` 成功；真实项目落盘
- 依赖：模型生成计划 → **BLOCKED**
- 预期：**BLOCKED**

### TC-5 调用真实文件工具
- 步骤：通过 sidecar 文件工具（`list_files/read_file/write_file`）操作项目工作区
- 断言：工具真实执行，返回真实文件内容；事件流记录 `tool.started/tool.completed`
- 依赖：无模型（工具直连 sidecar）→ **可测**
- 预期：**PASS**

### TC-6 创建真实项目文件
- 步骤：向项目工作区写入文件 → `listProjectFiles` 返回新文件
- 断言：文件真实存在；右侧「文件变更」面板显示
- 依赖：无模型 → **可测**
- 预期：**PASS**

### TC-7 展示实时事件
- 步骤：触发工具执行 → 订阅事件流 → 右侧「工具调用记录」实时更新
- 断言：`.rf-conv-event` 出现且带时间戳；事件类型符合 `rf.task.event.v1`
- 依赖：无模型（工具事件）→ **可测**
- 预期：**PASS**

### TC-8 恢复历史 Session
- 步骤：刷新页面 → 点击历史会话 → `getConversation` 返回 → 消息渲染
- 断言：会话项 `is-active`；Composer 仍可用
- 依赖：无模型 → **可测**（已验证 PASS）
- 预期：**PASS**

## 2. 执行状态汇总

| 用例 | 依赖模型 | 状态 |
|---|---|---|
| TC-1 创建新会话 | 否 | 可执行 |
| TC-2 发送任务（会话部分） | 否 | 可执行 |
| TC-3 真实模型流式 | 是 | **BLOCKED**（无有效 Key） |
| TC-4 Agent 任务计划 | 是 | **BLOCKED**（无有效 Key） |
| TC-5 真实文件工具 | 否 | 可执行 |
| TC-6 创建项目文件 | 否 | 可执行 |
| TC-7 实时事件 | 否 | 可执行 |
| TC-8 恢复 Session | 否 | 可执行（已 PASS） |

## 3. 解锁模型验收的步骤（待用户执行）
1. 获取有效 DeepSeek（或 OpenAI）API Key。
2. 重启 sidecar 并注入环境变量（不写入源码/Git/日志）：
   `$env:DEEPSEEK_API_KEY="<有效Key>"; python -m runtime.sidecar ...`
   （或用 `RF_LLM_PROVIDER/RF_LLM_BASE_URL/RF_LLM_MODEL/RF_LLM_KEY_ENV` 切换 Provider）
3. 通过 `/v1/agent/profile` 确认 `resolved` 无 error（不回显明文 Key）。
4. 运行 TC-3 / TC-4 真实模型用例。
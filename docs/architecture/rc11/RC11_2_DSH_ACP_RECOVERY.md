# RC11.2 Stage B — DSH ACP 真实恢复

> **类型**：DSH ACP 真实会话/恢复验证
> **执行日期**：2026-11-30
> **结论**：**NOT VERIFIED（真实 ACP 会话）** —— ACP 客户端契约层通过；真实 DSH ACP 服务不可用，未伪造

## 1. 验证方法

分两层核验，绝不以模拟响应冒充真实 ACP：

1. **契约层**：运行既有 `test_rc11_dsh_acp_adapter.py`（对真实 ACP 协议握手，使用一个 fake ACP agent 子进程，不涉及真实 DSH 二进制）。
2. **真实层**：`dsh_acp_real_probe.py` 直接驱动真实 `DshAcpAgentRuntime` 尝试连接**已安装的 `dsh` CLI**，完成 `initialize` / `newSession`，记录第一手结果。

未修改用户 DSH 模型配置，未输出密钥，未改变默认 Runtime。

## 2. 契约层验证（A/B 级，通过）

```
tests/unit/test_rc11_dsh_acp_adapter.py
15 passed, 3 warnings in 51.07s
```

覆盖：

| 能力 | 契约测试 | 结果 |
| --- | --- | --- |
| 协议版本常量 | `test_protocol_version_is_a_real_constant` | PASS |
| runtime_type | `test_runtime_type_is_dsh_acp` | PASS |
| 实现 AgentRuntime 契约 | `test_implements_agent_runtime_contract` | PASS |
| ACP 握手 + newSession + start 映射 | `test_real_handshake_start_maps_session_and_health` | PASS |
| cancel 命中映射会话 | `test_cancel_targets_the_mapped_session` | PASS |
| **resumeSession 复用既有会话** | `test_resume_reuses_the_existing_session` | PASS |
| 无会话时 resume 被拒 | `test_resume_without_session_is_refused` | PASS |
| 无会话时 checkpoint 不可用 | `test_checkpoint_without_session_is_unavailable` | PASS |
| session_update 记为真实事件 | `test_session_update_is_recorded_as_real_event` | PASS |
| permission_request 拒绝并记录 | `test_permission_request_is_denied_and_recorded` | PASS |
| approve 不可用 | `test_approve_is_not_available_to_the_adapter` | PASS |
| 错误传播（坏命令/超时/关闭） | `test_bad_command_fails_loudly` / `test_startup_timeout_fails_loudly` / `test_shutdown_after_success_closes_cleanly` | PASS |

**契约结论**：`DshAcpAgentRuntime` 是**真实的 ACP 客户端**（基于已安装的 `acp` SDK），`initialize` / `newSession` / `prompt` / `resumeSession` / `cancel` / Session ID 映射 / 错误传播 / Durable Checkpoint 对接在**协议层**实现且经测试验证。

## 3. 真实层验证（C/D 级，不可用）

### 3.1 环境核验

- `dsh` CLI 已安装：`dsh --version` → `0.1.5-rc.1`。
- 存在 `dsh` 的 `acp` profile（`~/.dsh/profiles/acp/package.json`，依赖 `@deepseek-ai/dsh-acp-app`），但 profile 内 `node_modules` **未安装任何 bundle**。

### 3.2 第一手探测结果（`dsh_acp_real_probe.py`）

以真实 `DshAcpAgentRuntime` 对已安装 `dsh` 发起真实 ACP 连接，4 种组合全部失败：

| command | args | 结果 |
| --- | --- | --- |
| `dsh` | `--profile acp` | 连接失败：`[WinError 2] 系统找不到指定的文件。` |
| `dsh` | 无 | 连接失败：`[WinError 2] 系统找不到指定的文件。` |
| `...\npm\dsh.CMD` | `--profile acp` | 连接失败：`Connection closed` |
| `...\npm\dsh.CMD` | 无 | 连接失败：`Connection closed` |

**结论**：已安装的 `dsh` CLI 是**profile 启动器**（`dsh web` / `dsh --profile ...`），**不是独立的 ACP 服务**——它不通过 stdio 提供 ACP 协议。裸名无法作为子进程被 `acp.spawn_agent_process` 找到（WinError 2）；解析到的 `.CMD` 能启动但 stdio 随即关闭（`Connection closed`），未完成 ACP 握手。

## 4. 逐项结论（区分层级）

| 能力 | 层级 | 结果 |
| --- | --- | --- |
| ACP 初始化（initialize） | 契约 | PASS（fake agent 真实握手） |
| session/new（newSession） | 契约 | PASS |
| prompt | 契约 | PASS（事件流） |
| session/resume（resumeSession） | 契约 | PASS（复用既有会话） |
| cancel | 契约 | PASS |
| Session ID 持久化/映射 | 契约 | PASS |
| 错误传播 | 契约 | PASS |
| Durable Checkpoint 对接 | 契约 | PASS（`checkpoint` 读真实 Durable 引擎） |
| **CLI 启动（真实 dsh 进程）** | 真实 | **NOT VERIFIED**（CLI 非 ACP 服务，无法建立 ACP 连接） |
| **ACP 握手（真实服务）** | 真实 | **NOT VERIFIED** |
| **ACP 会话创建（真实服务）** | 真实 | **NOT VERIFIED** |
| **真实模型请求** | 真实 | **NOT VERIFIED**（既无真实 ACP 服务，配置密钥亦无效） |
| **真实会话恢复** | 真实 | **NOT VERIFIED** |

## 5. 架构缺口（真实证据）

1. **DSH 无独立 ACP 服务端**：当前 `dsh` CLI（0.1.5-rc.1）仅作为 profile 启动器，未暴露 standalone ACP 命令。`DshAcpAgentRuntime` 作为客户端的实现是完整且经契约测试的，但**缺少可连接的真实 ACP 服务端**。
2. **acp profile 依赖未安装**：`dsh-profile-acp` 声明依赖 `@deepseek-ai/dsh-acp-app`，但本地 `node_modules` 未安装，无法 boot 出 ACP 应用。
3. **默认 Runtime 未接入 DSH**：主线 sidecar 仅注册 `openhands`，DSH ACP 未注册、非默认。

## 6. 结论

**NOT VERIFIED（真实层）/ PASS（契约层）。**

- DSH ACP **客户端契约完整**，`session/resume` 等能力在协议层实现并经测试验证。
- 真实 DSH ACP **服务端不可用**，无法完成真实会话创建、真实模型请求或真实会话恢复。此为**环境缺口**（无独立 ACP 服务 + 依赖未安装），非客户端实现缺陷，**不通过模拟响应宣称完成**。
- 待环境提供独立 DSH ACP 服务端后，可用既有客户端直接升级为真实验证。

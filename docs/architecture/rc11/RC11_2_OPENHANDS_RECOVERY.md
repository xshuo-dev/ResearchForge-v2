# RC11.2 Stage A — OpenHands 跨进程真实恢复

> **类型**：真实跨进程恢复验证
> **执行日期**：2026-11-30
> **工作目录**：`E:\ResearchForge`（隔离探针位于 `.work\rc11\rc11_2\oh_recovery\`）
> **结论**：**PARTIAL** —— 真实跨进程恢复链路全部通过；真实模型续跑因配置的密钥无效 **NOT VERIFIED**

## 1. 验证方法

使用**真实两个进程**共享同一份真实 SQLite 库，非 Mock：

- **进程 1**（`oh_recovery_probe.py phase1`）：创建真实任务，驱动真实 Durable 引擎到已校验 Checkpoint，记录幂等工具调用与待决外部副作用，提交后**硬崩溃**（`os._exit(3)`，无优雅关闭、无终态迁移）。
- **进程 2**（`oh_recovery_probe.py phase2`，新进程）：重新打开同一库，执行真实 `engine.recover()`，经**真实 `OpenHandsAgentRuntime.resume()`** 恢复，并对真实模型做可达性探测。

全程不修改用户模型配置、不输出密钥、不改变默认 Runtime。

## 2. 逐步证据

### 2.1 进程 1：建立可恢复状态后硬崩溃

`phase1.evidence.json`：

```json
{
  "task_id": "rc11-2-oh-task",
  "run_id": "run_d279283c31c9",
  "checkpoint_id": "ckpt_13816655eecf4590",
  "checkpoint_event_seq": 5,
  "durable_state": "CHECKPOINTED",
  "effect_status": "pending"
}
```

- 启动成功：真实任务、run、事件均已落库。
- Checkpoint 成功：`ckpt_13816655eecf4590`，绑定 `event_seq=5`。
- 原进程退出：进程以退出码 **3** 硬终止（`os._exit`），确认非优雅退出。

### 2.2 进程 2：真实恢复

`phase2.evidence.json`：

```json
{
  "state_before_recover": "CHECKPOINTED",
  "recovered_rows": [{"task_id": "rc11-2-oh-task", "state": "INTERRUPTED", "ok": true}],
  "state_after_recover": "INTERRUPTED",
  "effect_status_after_recover": "unknown",
  "checkpoint_survived": true,
  "checkpoint_verifies": true,
  "checkpoint_id": "ckpt_13816655eecf4590",
  "resume_handle_task_id": "task_1fddf8bd77eb",
  "resume_handle_checkpoint_id": "ckpt_13816655eecf4590",
  "resume_accepted": true,
  "state_after_resume": "RUNNING",
  "resume_error": null,
  "model_reachable": false,
  "model_error": "BadRequestError: ... Authentication Fails ... api key ... is invalid",
  "provider": "deepseek",
  "provider_key_present": true
}
```

- **新进程恢复**：`recover(force=True)` 识别到死亡 worker，将 RUNNING/CHECKPOINTED 任务标记为 **INTERRUPTED**。
- **Session/Checkpoint 恢复**：Checkpoint **跨进程存活**（`checkpoint_survived=true`）且**校验通过**（`checkpoint_verifies=true`），`resume()` 返回的 handle 携带**真实** `checkpoint_id`（非伪造）。
- **恢复后状态**：Durable 状态机推进至 **RUNNING**，`resume_accepted=true`，无错误。

### 2.3 工具调用连续性与副作用保护（`oh_continuity_check.py`）

```json
{
  "state": "RUNNING",
  "tool_status_attempt1": "unknown",
  "effects": [["publish:report.md", "unknown"]],
  "inspect_lease_acquired": true,
  "new_attempt_begin_tool": {"execute": false, "blocked_reason": "RECONCILIATION_REQUIRED"},
  "tool_invocation_rows": 1
}
```

- **未知外部副作用不盲目重放**：崩溃前 `pending` 的副作用被恢复为 **unknown**，需对账而非自动重试。
- **工具调用连续性**：`attempt=1` 的工具状态为 `unknown`；新 `attempt=2` 再次发起同一工具调用被**阻断**（`RECONCILIATION_REQUIRED`，`execute=false`）。
- **无重复执行**：`tool_invocations` 仅 **1 行**，未因进程重启产生重复工具调用记录。

## 3. 逐项结论

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 启动成功 | PASS | 真实任务/run/事件落库（phase1） |
| Checkpoint 成功 | PASS | `ckpt_13816655eecf4590`，event_seq=5 |
| 原进程退出 | PASS | 退出码 3（`os._exit`） |
| 新进程恢复 | PASS | 进程 2 `recover()` → INTERRUPTED |
| Session 恢复 | PASS | 真实 checkpoint 存活且校验通过，resume 携带真实 checkpoint_id |
| 工具调用连续性 | PASS | 无重复调用；unknown 副作用被阻断重放 |
| 未知副作用进入对账 | PASS | pending → unknown，`RECONCILIATION_REQUIRED` |
| 任务继续执行（状态推进） | PASS | 状态机 → RUNNING，resume_accepted |
| 真实模型续跑 | **NOT VERIFIED** | 配置的 DeepSeek 密钥无效（Authentication Fails） |

## 4. 真实模型边界（不得伪造）

进程 2 对真实模型做了可达性探测：`model_reachable=false`，DeepSeek 返回 **“Authentication Fails, your api key is invalid”**。

- 配置的密钥来自 `CREDENTIALS_PATH`（`~/.dsh/.credentials.yaml`），`keyLength=46`，未输出密钥内容。
- 因凭据无效，**真实模型续跑未验证**。按任务要求，不修改用户密钥，标记 **NOT VERIFIED**。
- 这意味着：跨进程的 **Durable 恢复链路、Checkpoint 校验、副作用保护、状态机推进**均为真实验证；**模型层的实际续跑**需有效凭据后补做。

## 5. 架构说明（OpenHands 恢复模型）

- OpenHands 以**进程内** `openhands.sdk` / `LocalConversation` 运行，无独立持久化会话可跨进程续接。
- 因此“跨进程恢复”= **sidecar 进程重启后，从 Durable 引擎的已校验 Checkpoint 启动一个新 attempt**，而非续接上一个进程的内存会话。
- `OpenHandsAgentRuntime.resume()` 明确采用此模型：校验真实 Checkpoint → 启动新 attempt → 记录 `INTERRUPTED → QUEUED → RUNNING` 迁移，**不伪造 Session ID、不从内存重放**。

## 6. 结论

**PARTIAL。** OpenHands 的**真实跨进程恢复链路完全可用**（Checkpoint 跨进程存活且校验、副作用对账、无重复工具调用、状态机推进），有真实双进程证据。**真实模型续跑因配置密钥无效标记 NOT VERIFIED**，待有效凭据后补做。

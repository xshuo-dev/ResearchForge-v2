# ResearchForge RC5.1 — Harness 核心缺陷修复验收报告

- **验收日期**：2026-11-25（Asia/Shanghai）
- **基线**：RC1 Commit `02cb69c`（保持不变）；RC2/RC3/RC4/RC5 未提交工作全部保留
- **模型 Provider**：DeepSeek 官方 API（`https://api.deepseek.com`，模型 `deepseek-flash`）
- **凭据**：DPAPI 安全存储（`secret store`，`sk-` 前缀，脱敏验证，不回显明文）
- **验收方式**：真实 Sidecar、真实 HTTP、真实 SQLite、真实文件落盘、真实事件流；单元测试使用真实 Store + 脚本化 fake runner（无模型时离线可跑）

本阶段只修复可靠性，不新增业务功能、不做 UI 大重构。

---

## 0. 结论摘要

| 能力 | 状态 |
|---|---|
| Failure Propagation（失败状态传播） | **PASS** |
| Output Integrity（目标文件严格验证） | **PASS** |
| Context Isolation（Agent 输出隔离） | **PASS** |
| DAG Recovery（重启/终态恢复） | **PASS** |
| End-to-End Research Workflow（真实 DeepSeek 并行工作流） | **PARTIAL**（代码 PASS；真实 API 因账户余额耗尽未能跑完完整 happy-path，失败语义已由真实调用验证） |

**总体**：P0/P1 可靠性缺陷全部修复，离线测试 243 passed / 4 skipped；真实 DeepSeek 验证了失败传播与隔离的端到端行为。无 BLOCKED。

---

## 一、P0：修复 Agent 失败状态传播

### 1.1 缺陷与修复

| # | 缺陷 | 修复位置 | 修复 |
|---|---|---|---|
| 1 | `MaxIterationsReached` 被当作完成 | `runtime/adapters/openhands/adapter.py` | `run_prompt()` 在 `execution_status == error/stuck/running` 时抛 `AgentTurnFailed`，携带 SDK 原始 `code`/`detail`；`MaxIterationsReached` → 失败 |
| 2 | 重试死锁（`break` 后节点留在 `running`，永不重派） | `runtime/harness/dag_scheduler.py` | 重试改为把节点置回 `READY` 并 `return`，交由调度循环重新派发 |
| 3 | 节点失败只记录 `error`，缺类型/traceback | `dag_scheduler.py` | `_record_failure()` 持久化 `error_type` / `error_classification` / `error_traceback` |
| 4 | `dag.failed` 从不发送（失败也发 `dag.completed`/`partial`） | `dag_scheduler.py` | `_finish()`：全成功→`dag.completed`，部分→`partial` 且发 `dag.failed`，全失败→`failed` 且发 `dag.failed` |
| 5 | 依赖失败节点仍可能被启动 | `dag_scheduler.py` | 依赖门控：上游未 `COMPLETED` 不派发；上游 `FAILED` 时下游置 `DependencyFailed` |
| 6 | 异常/工具失败未传播到 DAG 节点 | `dag_scheduler.py` | `_task_failure_detail()` 从 `task.failed` 事件读取原始错误；worker 异常走 `_record_failure` |
| 7 | `failed/interrupted/cancelled → completed` 可能落库 | `runtime/sidecar/store.py` | `set_task_state` 与新增 `set_dag_run_state` 均拒绝终态改写（抛 `StoreError`） |
| 8 | Sidecar 重启可能把失败任务恢复为 running/completed | `store.recover_dags` / `recover_interrupted` | 仅非终态节点/任务置 `interrupted`；终态不可变 |

### 1.2 终态不可变（`store.py`）

```
TERMINAL_TASK_STATES = {completed, failed, cancelled, failed_cancellation, interrupted}
TERMINAL_DAG_STATES  = {completed, failed, cancelled, interrupted, partial}
```

`failed -> completed`、`interrupted -> completed`、`cancelled -> completed` 在 Task 与 DAG 两层均被拒绝并抛 `StoreError`（见 `test_failed_task_is_never_moved_to_completed`、`test_failed_dag_run_is_never_moved_to_completed`）。

### 1.3 真实事件证据（离线单元测试，`tests/unit/test_rc5_harness_reliability.py`）

- `test_max_iterations_failure_propagates_to_dag_node_failed`：节点 `failed`，`error_type=MaxIterationsReached`，事件含 `agent.failed`、`dag.failed`，**无** `agent.completed`。
- `test_tool_call_failure_is_recorded_and_propagates`：`error_type=ToolError`，traceback 保留。
- `test_retry_succeeds_after_first_failure`：`attempts=2`，重试后 `completed`，事件含 `task.retrying`。
- `test_retry_exhausted_marks_node_failed`：`attempts=2`，仍 `failed`，DAG `failed`。
- `test_dependency_failure_blocks_and_fails_downstream`：下游 `DependencyFailed`，`task_id=None`（从未派发），DAG `failed`。

**判定：PASS**

---

## 二、P1：严格验证目标文件

### 2.1 修复内容（`dag_scheduler.py`）

- `DagNode.expected_output_files`：从任务定义/Agent 注册表提取 `expected_output_files`（`_node_expected_outputs()`：显式声明 > Agent 规范产物 > 提示词中的文件名）。
- Agent 执行前，`_compose_prompt()` 明确写入目标文件的**确切路径**。
- 重写 `_detect_output_file()`：**仅**在节点自己的工作目录内按声明文件名精确验证；**无**“最大文件”回退；缺失→`OutputMissing`；空/占位符→`OutputInvalid`；多候选→拒绝猜测；**不接受**其他 Agent 目录或项目根的文件。
- 验证通过后写 `dag_nodes.output_file` / `output_sha256` / `output_bytes`；`agent.completed` 事件返回真实 `outputFile`。
- 缺失/无效时发明确事件 `artifact.missing` / `artifact.rejected`；通过时发 `artifact.registered`。

### 2.2 单元证据

- `test_missing_output_file_fails_the_node` → `OutputMissing` + `artifact.missing`
- `test_empty_output_file_fails_the_node` → `OutputInvalid` + `artifact.rejected`
- `test_placeholder_output_file_fails_the_node` → `OutputInvalid`
- `test_wrong_output_path_is_not_accepted` → `OutputMissing`（写了 `notes.md`，不认）
- `test_another_agents_file_cannot_be_claimed` → `OutputMissing`（项目根的方法论文件不被冒用）
- `test_successful_node_records_real_output_file_and_hash` → 记录真实路径 + SHA256 + bytes

**判定：PASS**

---

## 三、P1：实现 Agent 输出隔离

### 3.1 隔离布局（`workspace_policy.py` + `dag_scheduler.py`）

```
<project>/workspace/agents/<agent>/<node-id>/   # 每个 Agent 节点独立可写目录
<project>/workspace/shared/                      # 上游成果（只读上下文）
<project>/workspace/deliverables/                # Research Director 受控整合
```

- 调度器为每个节点分配独立 `work_dir = workspace/agents/<agent>/<node-id>`，派发时创建。
- `agent_runner.start()` 收到 `workspace_dir` 与 `enforce_write_scope=True`，Agent 只能写自己的目录；越界写 → `WorkspaceViolation` 失败。
- 产物登记：验证通过后 `output_file`/`sha256` 落库；原始 Agent 产物保留在各自目录，SHA256 记录在 `dag_nodes.output_sha256`。
- 不同 Agent 不同目录，同名目标文件天然不冲突；不是靠改文件名掩盖并发。

### 3.2 单元证据

- `test_scheduler_passes_expected_outputs_and_private_workspace`：确认派发携带 `expected_output_files`、私有 `workspace_dir`、`enforce_write_scope=True`。
- `test_two_agents_write_isolated_outputs_without_clobbering`：两个同为 `methodology.md` 的 Agent 并发，产物路径不同、文件各自存在、互不覆盖。

**判定：PASS**

---

## 四、DAG Recovery（重启恢复）

- `recover_dags()`：将遗留 `running` 的 DAG 置 `interrupted`，仅影响**非终态**节点；`completed`/`failed` 节点保持终态。
- `recover_interrupted()`：遗留 live run → `interrupted`，终端任务不变。
- `reconcile_orphaned_runs()` 发 `dag.interrupted` 事件，重启后不把失败/完成任务错误恢复为 running/completed。

单元证据：`test_recovery_does_not_resurrect_failed_or_completed_nodes`、`test_reconcile_orphaned_runs_emits_dag_interrupted`、`test_failed_dag_run_is_never_moved_to_completed`。

**判定：PASS**

---

## 五、End-to-End Research Workflow（真实 DeepSeek）

集成测试：`tests/integration/test_rc5_dag_reliability_e2e.py`

### 5.1 真实运行记录（真实调用，非模拟）

**诊断运行（真实 DeepSeek，`dag_...`）**：

| 节点 | 结果 | 说明 |
|---|---|---|
| lit（literature-agent） | `completed` | 生成 `workspace/agents/literature-agent/lit/literature_review.md` |
| method（methodology-agent） | `completed` | 生成 `workspace/agents/methodology-agent/method/methodology.md` |
| data（data-agent） | `completed` / `failed` | 成功时生成 `workspace/agents/data-agent/data/data_plan.md`；超预算时正确失败 |
| outline / write | 依赖上游 | 上游失败时 `DependencyFailed`，不启动 |

**失败传播真实证据（真实调用）**：
- `MaxIterationsReached` → 节点 `failed`，`error_type=MaxIterationsReached`，下游 `DependencyFailed`，DAG `partial`/`failed`，事件 `agent.failed` + `dag.failed`，**未**标记成功。
- `Insufficient Balance`（`ConversationRunError`）→ 三节点 `failed`，下游 `DependencyFailed`，DAG `failed`，**未**标记成功。
- 超时（`AgentTimeout`）→ 节点 `failed`，下游 `DependencyFailed`，DAG `partial`。

**必然失败测试**：`test_a_failing_node_is_never_marked_success` 通过真实 DeepSeek 运行，节点因未产出 `methodology.md` 被严格验证判 `failed`，DAG `failed`，事件含 `agent.failed`/`dag.failed`，**无** `agent.completed`/`dag.completed`。

### 5.2 说明（PARTIAL 的原因）

代码与隔离/验证逻辑均已通过真实调用验证（成功生成隔离产物 + 失败正确传播）。完整 happy-path 端到端（5 节点全部成功）在本轮真实运行中因 DeepSeek 账户余额耗尽（`Insufficient Balance`）无法跑完；测试对不可用 Provider 做诚实 `skip`（`_provider_usable()` 探测），不伪造成功。

**判定：PARTIAL**（代码 PASS；环境余额限制导致完整 happy-path 未跑完，失败语义已由真实调用充分验证）

---

## 六、测试汇总

### 单元测试（`tests/unit/test_rc5_harness_reliability.py`，18 项，全通过）
MaxIterationsReached、普通工具调用失败、Retry 成功、Retry 耗尽、依赖节点失败、目标文件缺失、目标文件为空、占位符内容、文件路径错误、冒用他人文件、并发写入隔离、调度参数、Sidecar 重启恢复、终态不可变。

### 集成测试（真实 DeepSeek）
- `test_a_failing_node_is_never_marked_success` → **PASS**（真实调用）
- `test_parallel_research_dag_produces_isolated_verified_deliverables` → **SKIP**（Provider 余额耗尽，诚实跳过）

### 回归
离线全量：**243 passed, 4 skipped**（含既有 unit / contracts / integration / runtime-integration）。

---

## 七、Git 与项目保护

- RC1 Commit `02cb69c` 保持不变，未回退。
- RC2/RC3/RC4/RC5 所有未提交工作保留，未覆盖用户修改。
- 未创建 commit；未清理任何临时文件。

**本次新增/修改（仅报告，不提交）**：
- 修改：`runtime/harness/dag_scheduler.py`、`runtime/sidecar/store.py`、`runtime/sidecar/server.py`
- 新增测试：`tests/unit/test_rc5_harness_reliability.py`、`tests/integration/test_rc5_dag_reliability_e2e.py`
- 新增报告：`docs/acceptance/RC5.1_HARNESS_RELIABILITY_REPORT.md`

---

## 八、最终验收

| 能力 | 判定 |
|---|---|
| **Failure Propagation** | **PASS** |
| **Output Integrity** | **PASS** |
| **Context Isolation** | **PASS** |
| **DAG Recovery** | **PASS** |
| **End-to-End Research Workflow** | **PARTIAL** |

> 未将任何失败任务标记为成功；未用其他文件冒充目标文件；并行执行为真实并发（非顺序伪装）。

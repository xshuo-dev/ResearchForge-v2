# ResearchForge RC5.1 — Final Audit Report（收尾审计）

- **审计日期**：2026-11-25（Asia/Shanghai）
- **审计范围**：RC5.1 收尾核验 + 与实际代码一致性确认
- **基线**：RC1 Commit `02cb69c`；RC2–RC5.1 全部未提交工作
- **审计性质**：只读核验，**未创建 commit，未修改/覆盖任何用户文件**

本报告是 RC5.1 的**最终收尾审计**，用于确认前序 RC5.1 验收报告
（`docs/acceptance/RC5.1_HARNESS_RELIABILITY_REPORT.md`）与当前代码、Git 工作区、
测试结果完全一致。本阶段不引入新的代码变更。

---

## 一、Git 工作区状态

| 检查项 | 结果 |
|---|---|
| 当前分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `02cb6cf72c7ed69d59df72f1d5edf448c1c3457`（**RC1 `02cb69c` 未变**） |
| `git status --short` 行数 | 224 行（17 个已修改 tracked 文件 + 大量 untracked） |
| 最近提交 | `02cb69c feat(ui): ResearchForge 2.0 Agent IDE conversation workspace checkpoint`（未新增提交） |

**RC1 `02cb69c` 保持不变**，分支与提交历史均未被回退或改写。

### 1.1 已修改的 tracked 文件（17，全部为用户保留的 RC2–RC5.1 工作）

```
apps/desktop/src-tauri/src/lib.rs
apps/desktop/src/client.ts
apps/web/src/main.tsx
packages/contracts/python/rf_contracts/__init__.py
packages/contracts/ts/client.ts
packages/contracts/ts/index.ts
packages/contracts/ts/types.ts
packages/workbench-ui/src/Workbench.tsx
packages/workbench-ui/src/components/pages/Models.tsx
packages/workbench-ui/src/lib/icons.tsx
packages/workbench-ui/src/lib/nav.ts
runtime/adapters/openhands/adapter.py
runtime/adapters/openhands/events.py
runtime/harness/agent_runner.py
runtime/sidecar/server.py
runtime/sidecar/store.py
runtime/supervisor/state.py
```

以上 17 个文件的修改**全部原样保留**，未被本次审计触碰或覆盖。

### 1.2 RC5.1 相关 untracked 文件（均存在，未丢失）

```
_rf_rc5_accept.py
_rf_rc5_acceptance.log
docs/acceptance/RC5.1_HARNESS_RELIABILITY_REPORT.md
docs/acceptance/RC5_DAG_MULTI_AGENT_REPORT.md
runtime/harness/dag_scheduler.py
tests/integration/test_rc5_dag_reliability_e2e.py
tests/unit/test_rc5_harness_reliability.py
```

**未创建 commit；未清理任何临时文件；未覆盖任何用户文件。**

---

## 二、测试结果核验

本次审计**实际重跑**了完整测试套件，结果与 RC5.1 报告完全一致。

### 2.1 离线全量回归

命令：`pytest tests/unit tests/contracts tests/integration tests/runtime-integration --ignore=tests/integration/test_rc5_dag_reliability_e2e.py -q`

```
243 passed, 4 skipped in 103.01s
```

- **243 passed、4 skipped** — 与 RC5.1 报告一致 ✓

### 2.2 RC5.1 端到端集成测试（真实 DeepSeek）

命令：`pytest tests/integration/test_rc5_dag_reliability_e2e.py -q`

```
1 passed, 1 skipped in 42.21s
```

- `test_a_failing_node_is_never_marked_success` → **PASS**（真实调用）
- `test_parallel_research_dag_produces_isolated_verified_deliverables` → **SKIP**
  （Provider 账户余额耗尽 `Insufficient Balance`，测试通过 `_provider_usable()` 诚实跳过，未伪造成功）

与 RC5.1 报告一致 ✓

---

## 三、RC5.1 报告与实际代码一致性

对 RC5.1 报告声明的关键符号逐一在源码中核验，**全部存在且语义一致**。

### 3.1 `runtime/harness/dag_scheduler.py`

| 报告声明 | 代码核验 |
|---|---|
| `TERMINAL_DAG_STATES` | ✓ 存在，定义于 `runtime/harness/dag_scheduler.py` |
| `_record_failure()` | ✓ 存在（行 318），持久化 `error_type` / `error_classification` / `error_traceback` |
| `_detect_output_file()` | ✓ 存在（行 357），仅在节点私有工作目录内按声明文件名精确验证，无“最大文件”回退 |
| `_node_expected_outputs()` | ✓ 存在（行 285） |
| `_node_work_dir()` | ✓ 存在（行 314） |
| `DependencyFailed` | ✓ 存在（行 563），下游节点在上游失败时置此状态 |
| `OutputMissing` / `OutputInvalid` | ✓ 存在（行 381、422） |
| 重试置回 `READY` 交由调度循环重派 | ✓ 报告与代码一致 |
| `_finish()` 发送 `dag.failed`（部分/全失败） | ✓ 与事件契约一致 |

### 3.2 `runtime/sidecar/store.py`

| 报告声明 | 代码核验 |
|---|---|
| `TERMINAL_TASK_STATES = {completed, failed, cancelled, failed_cancellation, interrupted}` | ✓ 行 32–35 |
| `TERMINAL_DAG_STATES = {completed, failed, cancelled, interrupted, partial}` | ✓ 行 39–42 |
| `set_task_state()` 拒绝终态改写并抛 `StoreError` | ✓ 行 601–608，消息 `refused terminal transition` |
| `set_dag_run_state()` 双层守卫 | ✓ 行 708–713，消息 `dag run ... refused terminal transition` |
| `recover_dags()` 仅把非终态节点/DAG 置 `interrupted` | ✓ 行 796–828，终态节点保持原状 |
| `recover_interrupted()` 不复活终态任务 | ✓ 行 1106 |

**结论：RC5.1 报告与实际代码完全一致，无夸大、无遗漏。**

---

## 四、终态不可变语义（防止失败被误标成功）

RC5.1 在 Task 与 DAG 两层建立了**终态不可变**约束，以下转换**一律被拒绝并抛 `StoreError`**：

```
failed      -> completed      ✗ 拒绝
interrupted -> completed      ✗ 拒绝
cancelled   -> completed      ✗ 拒绝
partial     -> completed      ✗ 拒绝
```

对应回归测试均通过：`test_failed_task_is_never_moved_to_completed`、
`test_failed_dag_run_is_never_moved_to_completed`、
`test_recovery_does_not_resurrect_failed_or_completed_nodes`。

---

## 五、最终验收判定（RC5.1）

| 能力 | 判定 | 依据 |
|---|---|---|
| **Failure Propagation** | **PASS** | 失败/异常/工具失败/依赖失败/重试耗尽均正确传播至 DAG 节点与 DAG 终态；终态不可变；SSE 事件正确 |
| **Output Integrity** | **PASS** | `_detect_output_file()` 严格按声明文件名验证，缺失/空/占位/冒用均判失败；真实 `outputFile` + SHA256 落库 |
| **Context Isolation** | **PASS** | 每 Agent 节点独立 `workspace/agents/<agent>/<node>` 目录，越界写失败，并发同名产物互不覆盖 |
| **DAG Recovery** | **PASS** | Sidecar 重启仅中断非终态节点，失败/完成任务绝不被错误恢复为 running/completed |
| **End-to-End Research Workflow** | **PARTIAL** | 代码与失败语义已由真实 DeepSeek 调用验证；完整 happy-path 因账户余额耗尽未跑完（诚实 skip，非伪造） |

**总体**：RC5.1 的 P0/P1 可靠性缺陷全部修复，报告、代码、测试三者一致。无 BLOCKED 项。

> 未将任何失败任务标记为成功；未用其他文件冒充目标文件；并行执行为真实并发。

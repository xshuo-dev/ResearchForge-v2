# RC5.1 遗留 13 项测试 — 独立修复评估

- **评估日期**：2026-11-27（Asia/Shanghai）
- **评估性质**：**只读审计**（未修改任何代码、测试、数据库或 Schema；未 commit/reset/clean/rebase）
- **评估对象**：`tests/unit/test_rc5_harness_reliability.py` 的 13 项失败
- **评估结论**：13 项失败为**单一根因——测试夹具 `FakeAgentRunner.start()` 未跟进生产 `AgentRunner.start()` 的新契约（缺 `dag_id`/`agent_name`）**。生产代码无缺陷。最小修复为**仅改测试夹具**，并用内存探针实证：补参后 18/18 通过。**修复尚未实施，等待人工审批。**

## 1. 执行前保护核验

```
git branch --show-current   # fix/thesis-workspace-delivery-rc1（未变）
git rev-parse HEAD          # ca595a5e34167f423c8aa1b764c03aa54b8dae1a
git merge-base --is-ancestor 02cb69c… HEAD   # 退出码 0：RC1 基线仍为祖先
```
- 全程只读：未改动仓库任何文件；仅在本评估报告与 `.work/` 下临时探针脚本中操作（探针为审计instrumentation，非仓库代码）。

## 2. 复现结果

命令：
```
.venv\Scripts\python.exe -m pytest tests/unit/test_rc5_harness_reliability.py -v --tb=long
```
结果：**13 failed, 5 passed in 35.38s**（完整日志：`.work/_rc51_repro.log`）。

### 2.1 13 项逐项结果

| # | 测试 | 观测 | 期望 |
|---|---|---|---|
| 1 | `test_max_iterations_failure_propagates_to_dag_node_failed` | `node.error_type == 'TypeError'` | `'MaxIterationsReached'` |
| 2 | `test_tool_call_failure_is_recorded_and_propagates` | `'TypeError'` | `'ToolError'` |
| 3 | `test_retry_succeeds_after_first_failure` | node `'failed'` | `'completed'` |
| 4 | `test_retry_exhausted_marks_node_failed` | `assert 1 == 2`（attempts 只记 1） | 2 次尝试 |
| 5 | `test_dependency_failure_blocks_and_fails_downstream` | `len(runner.calls) == 0` | 首个节点被派发（=1） |
| 6 | `test_missing_output_file_fails_the_node` | `'TypeError'` | `'OutputMissing'` |
| 7 | `test_empty_output_file_fails_the_node` | `'TypeError'` | `'OutputInvalid'` |
| 8 | `test_placeholder_output_file_fails_the_node` | `'TypeError'` | `'OutputInvalid'` |
| 9 | `test_wrong_output_path_is_not_accepted` | `'TypeError'` | `'OutputMissing'` |
| 10 | `test_another_agents_file_cannot_be_claimed` | `'TypeError'` | `'OutputMissing'` |
| 11 | `test_successful_node_records_real_output_file_and_hash` | node `'failed'` | `'completed'` |
| 12 | `test_two_agents_write_isolated_outputs_without_clobbering` | node `'failed'` | `'completed'` |
| 13 | `test_scheduler_passes_expected_outputs_and_private_workspace` | `IndexError: list index out of range`（`runner.calls[0]`） | 有调用记录 |

### 2.2 当前通过的 5 项（不经 DAG 派发，与夹具无关）
`test_max_iterations_reached_maps_to_agent_turn_failed`、`test_failed_task_is_never_moved_to_completed`、
`test_failed_dag_run_is_never_moved_to_completed`、`test_recovery_does_not_resurrect_failed_or_completed_nodes`、
`test_reconcile_orphaned_runs_emits_dag_interrupted`。这 5 项直接验证事件映射/恢复/reconcile，不经过 `_dispatch_node`。

## 3. 真实失败日志（摘录）

```
__________ test_max_iterations_failure_propagates_to_dag_node_failed __________
    ...
    assert node["state"] == FAILED
>   assert node["error_type"] == "MaxIterationsReached"
E   AssertionError: assert 'TypeError' == 'MaxIterationsReached'

___________ test_scheduler_passes_expected_outputs_and_private_workspace ____________
    _wait_terminal(scheduler, result["dagId"])
>   call = runner.calls[0]
E   IndexError: list index out of range
```

## 4. 根因证据（完整调用链）

1. **派发点**：`runtime/harness/dag_scheduler.py:506` `return self.agent.start(...)`，在 `:516` 传
   `dag_id=rt["dag_id"]`、`:517` 传 `agent_name=str(node.get("agent") or "")`。
2. **真实契约**：`runtime/harness/agent_runner.py:278-279` 定义 `dag_id: str = ""`、`agent_name: str = ""`——
   真实 `AgentRunner.start()` **接受**这两个参数。
3. **夹具契约**：`tests/unit/test_rc5_harness_reliability.py:51` 的 `FakeAgentRunner.start()` 形参止于
   `:62 enforce_write_scope: bool = False`，**未声明** `dag_id`/`agent_name`。
4. **异常**：以未打补丁的夹具直接调用可复现：
   ```
   TypeError: FakeAgentRunner.start() got an unexpected keyword argument 'dag_id'
   ```
5. **被吞并记入节点**：`runtime/harness/dag_scheduler.py:744` `except Exception as error:` →
   `:749 error_type=type(error).__name__`，于是节点 `error_type="TypeError"`，节点失败。
6. **连锁表现**：`start()` 抛错发生在方法体第一行（`self.calls.append`）之前，故 `runner.calls` 为空 →
   依赖/调度/IndexError 类断言失败；节点被标 `failed` → “应 completed” 的用例失败；`attempts` 未推进到 2。

### 4.1 实证探针（不改仓库文件）
在 `.work/` 中用 `importlib` 加载该测试模块，**仅在内存中**为 `FakeAgentRunner.start` 增加两个带默认值的
关键字参数（`dag_id=""`、`agent_name=""`，转发给原实现），再逐项执行：
```
13 项失败用例：PASS 13 / FAIL 0
全部 18 项：    PASS 18 / FAIL 0
```
证据文件：`.work/_rc51_probe.py`、`.work/_rc51_probe_all.py`。这证明**补参即修复，且不破坏原本通过的 5 项**。

### 4.2 契约漂移的成因
`agent_runner.py` 已跟踪但处于工作区修改（`M`），`dag_scheduler.py` 与测试文件均为**未提交新文件（`??`）**。
即 `dag_id`/`agent_name` 是在未提交的 RC5–RC6 批次中为模型调用/成本归因加入 `AgentRunner.start` 与调度器派发，
而同一批次内的测试夹具未同步更新——是**同批次内的契约漂移**，非跨阶段回归。

## 5. 问题分类

| 分类 | 结论 |
|---|---|
| 测试夹具问题 | **是（唯一根因）**：`FakeAgentRunner.start()` 缺 `dag_id`/`agent_name` |
| 接口契约不一致 | **是**：夹具签名 ≠ `AgentRunner.start()` 签名（`:278-279`） |
| 业务实现缺陷 | **否**：真实 `AgentRunner` 与 `DagScheduler` 契约一致，派发逻辑与异常记录正确 |
| 测试断言过时 | **否**：断言本身符合预期契约；失败源于夹具未真正驱动脚本 |
| 环境/依赖问题 | **否**：13 项均为离线确定性用例，无网络依赖 |

## 6. 最小修复方案

- **修改文件**：**仅** `tests/unit/test_rc5_harness_reliability.py`。
- **改动内容**：在 `FakeAgentRunner.start()` 形参尾部新增
  `dag_id: str = ""`、`agent_name: str = ""`（可选地把二者记入 `self.calls[...]` 以备断言，当前测试并不依赖它们）。
- **是否需要改生产代码**：**否**。`AgentRunner.start` 已接受这两个参数，`DagScheduler` 行为正确。
- **是否仅需修测试夹具**：**是**。
- **是否影响 RC1–RC10 功能**：**否**，纯测试文件改动，不触及任何生产模块、数据库或迁移。

## 7. 影响范围与回归风险

- **影响面**：仅该单元测试文件（1 处夹具签名）。经全仓检索，`class FakeAgentRunner` 仅存在于该文件，无其他受影响夹具。
- **回归风险**：**低**。探针显示补参后该文件 18/18 通过；新增参数带默认值，不改变既有调用。
- **修复后需执行的回归**：
  1. `pytest tests/unit/test_rc5_harness_reliability.py`（应 18 passed）。
  2. `pytest tests/integration/test_rc5_dag_reliability_e2e.py`（见 §8 相邻观察，真实 provider 依赖）。
  3. 主线回归：RC1 对话 + RC6.1–RC10 套件（与本评估已跑通的 328 项同集），确认无副作用。

## 8. 相邻观察（范围外，不计入 13 项）

`tests/integration/test_rc5_dag_reliability_e2e.py` 有 **1 项失败**：
`test_parallel_research_dag_produces_isolated_verified_deliverables`（`assert 'failed' == 'completed'`）。
该用例经 `_provider_usable()` 命中**真实 DeepSeek provider**（未跳过），失败性质与夹具问题**无关**
（使用真实 `AgentRunner`，其签名正确）。根因**未验证**，可能为真实模型输出/交付物校验或运行期 provider 抖动，
需独立 triage。**本报告不对其根因下结论，也不将其计入 13 项。**

## 9. 风险评估与优先级

| 项 | 评估 |
|---|---|
| 严重度 | 低（仅测试夹具；不影响生产运行） |
| 修复复杂度 | 极低（2 个带默认值形参） |
| 修复风险 | 低（测试文件孤岛改动） |
| 优先级 | 中（消除红测噪声，恢复 RC5.1 可靠性套件为全绿） |

## 10. 是否建议进入独立修复阶段

**建议：是。** 根因已由代码证据 + 内存探针双重证实，修复为测试夹具层的 2 行签名补全，零生产影响、低回归风险。
但按本任务“只读审计、不自行实施修复”的要求，**本次未做任何修改**，等待人工审批后再进入独立修复阶段。

## 11. 评估验收矩阵

| 评估项 | 结果 |
|---|---|
| 复现 13 项失败并记录名称/异常/调用栈 | **完成**（§2、§3） |
| 审计 FakeAgentRunner / dag_scheduler / Runner / 夹具 / 契约 | **完成**（§4） |
| 13 项分类 | **完成**（§5：统一为测试夹具/契约不一致） |
| 根因实证（非推断） | **完成**（§4.1 探针：补参后 18/18） |
| 最小修复方案与影响/回归 | **完成**（§6、§7） |
| 优先级与风险 | **完成**（§9） |
| 修复实施 | **已实施（2026-11-27，经授权；仅测试夹具）** — 见 §12 |
| 13 项当前状态 | **已修复**：18/18 通过（修复前 13 failed/5 passed） |

> 本报告 §1–§11 为评估阶段的只读结论；§12 为获批后的修复记录，二者按时间先后保存，不覆盖评估证据。

## 12. 修复记录（已授权实施 · 2026-11-27）

### 12.1 修改前后差异（唯一改动）
文件：`tests/unit/test_rc5_harness_reliability.py`（唯一授权文件）
```diff
@@ def start(
         expected_output_files=None,
         workspace_dir=None,
         enforce_write_scope: bool = False,
+        dag_id: str = "",
+        agent_name: str = "",
     ) -> dict[str, Any]:
```
- 仅新增两个带默认值的关键字参数（现位于 `:63`、`:64`），未改动方法体、未记录到 `calls`、未改任何断言。
- 保持原有测试逻辑与默认行为不变（两参数默认空串，形同忽略）。

### 12.2 18 项专项测试结果（P1）
```
tests/unit/test_rc5_harness_reliability.py  ...  18 passed in 23.92s
```
全部 18 项 PASSED（原 13 失败 + 原 5 通过均绿）。原始日志：`.work/_rc51_fixed.log`。

### 12.3 完整回归结果（P2 / P6）
```
328 passed, 4 deselected in 37.16s     # 命令带 -m "not realnetwork"
```
- RC1–RC10 原有 328 项全部 PASS，无回归。
- **4 条 `realnetwork` 真实网络测试被 deselect**，未混入通过率（P6）。
- 原始日志：`.work/_rc51_regression.log`。

### 12.4 Git diff / 文件变更范围（P4）
- 授权文件为**未跟踪文件**（`??`），其内容差异即 12.1 的 2 行新增。
- **已跟踪文件 diff 与修复前完全一致**：`21 files changed, 3853 insertions(+), 149 deletions(-)`（未增未减），证明本次未改动任何生产代码/数据库/其他已跟踪文件。
- 相关路径状态：`runtime/harness/agent_runner.py` 保持既有 `M`（RC6 遗留，非本次修改）、`runtime/harness/dag_scheduler.py` 保持 `??`（非本次修改）、测试文件 `??`（本次授权修改）。

### 12.5 生产代码与保护核验（P3 / P5）
- **生产代码未修改**：本次仅运行一次 `apply_patch` 于授权测试文件；`AgentRunner`、`DAG Scheduler`、数据库、Schema 均未触碰（schema 仍为 v22）。
- 分支 `fix/thesis-workspace-delivery-rc1`、HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` 未变；`git merge-base --is-ancestor 02cb69c… HEAD` 退出码 0，RC1 基线仍为祖先、未被改写。
- 未创建 commit，未执行 reset/clean/rebase，未进入 RC11。

### 12.6 独立问题（不属于本次授权）
`tests/integration/test_rc5_dag_reliability_e2e.py::test_parallel_research_dag_produces_isolated_verified_deliverables`
（真实 DeepSeek provider 路径）保持原状，**NOT VERIFIED** — 未纳入本次修复与回归，根因未定。

### 12.7 最终验收结论

| 验证项 | 结果 |
|---|---|
| P1 RC5.1 专项 18/18 PASS | **PASS** |
| P2 RC1–RC10 回归 328 PASS | **PASS** |
| P3 生产代码未修改 | **PASS（已核验）** |
| P4 仅授权文件变化 | **PASS（已跟踪 diff 未变）** |
| P5 分支/HEAD/RC1 基线未变 | **PASS** |
| P6 真实网络测试未混入通过率 | **PASS（4 deselected）** |

**结论：RC5.1 遗留 13 项已修复并验证——PASS（仅测试夹具，零生产影响）。** 独立 e2e 真实 provider 问题标记 NOT VERIFIED，保持原状。修复完成，停止，等待下一步指令。

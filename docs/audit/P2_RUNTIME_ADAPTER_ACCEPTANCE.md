# P2 — Runtime Adapter 验收报告

> 归属：`docs/audit/` · 阶段：V2 P2 · 日期：2026-11-27
> 工作区：`E:\ResearchForge-V2-SideLine`（侧线，**未合入主线**）
> 前置：P1 DSH Integration Probe = **PASS**（`docs/audit/P1_DSH_INTEGRATION_ACCEPTANCE.md`）

## 1. 结论

**P2 判定：PASS（离线契约层）。**

- 统一 `AgentRuntime` 七方法抽象已落地，契约未修改。
- 现有 OpenHands 执行循环已收敛到该接口，**未删除、未重写**原实现。
- DSH 适配器已实现但保持 **EXPERIMENTAL**，未设为默认 Runtime，未标 production-ready。
- 两实现通过**同一套**契约用例集。
- 领域层代码未新增对任一 Runtime 内部模块的依赖。

**明确未验证（NOT VERIFIED）**：

- 通过本适配器发起 OpenHands 真实模型调用（本轮仅离线桩）。
- 通过本适配器发起 DSH 真实模型调用（P1 的探针证据独立存在，不等于本模块已复现）。
- 双 Runtime 在真实模型下并行执行、长时间稳定性、性能基线。
- 跨进程故障注入与断点续跑（属 P3 / P8 范围）。

> 结论仅覆盖“接口收敛与契约一致性”，**不等于生产可用**，也不代表允许切换生产默认 Runtime。

## 2. 范围与不变量

| 不变量 | 本轮执行情况 |
| --- | --- |
| 不修改主线业务代码 / DB / 迁移 / 配置 | 仅在侧线 `E:\ResearchForge-V2-SideLine` 修改 |
| 不重写、不删除现有 OpenHands 实现 | `runtime/adapters/openhands/adapter.py` 未改动 |
| 不切换默认 Runtime | 默认仍为 `openhands` |
| 不伪造真实模型调用 | 全部测试为离线桩；未产生任何 token 记录 |
| 不安装第三方插件 | 未安装 |
| 修改以可审核补丁交付 | 本文 §5 给出文件清单与回滚 |

## 3. 设计落地

设计依据：`docs/architecture/v2/RUNTIME_ADAPTER_DESIGN.md`（本轮已回填实现状态）。

### 3.1 七方法契约（未变更）

```python
create_task(spec) -> TaskHandle
execute_task(task_id, *, resume=False) -> str
get_task_status(task_id) -> RuntimeStatus
get_events(task_id, *, after_seq=0, limit=200) -> list[RuntimeEvent]
cancel_task(task_id, *, reason="") -> RuntimeStatus
get_result(task_id) -> TaskResult
health_check() -> RuntimeHealth
```

数据契约：`TaskSpec` / `TaskHandle` / `RuntimeStatus` / `RuntimeHealth` / `TaskResult`；
统一错误 `RuntimeError_(code, message, retryable, task_id)`。

事件协议复用既有 `rf.task.event.v1`（`runtime.adapters.openhands.events.RuntimeEvent`），
未引入第二套事件格式。

### 3.2 语义约定（P2 明确）

| 方法 | 约定 |
| --- | --- |
| `create_task` | 幂等：同 `task_id` 重复调用返回既有 handle；**只登记，不执行** |
| `execute_task` | 无存活运行时返回既有 run；任务已终态 → `TASK_TERMINAL`；任务自称 RUNNING 但无存活运行 → `RUNTIME_STALE`（需 `resume=True`） |
| `get_task_status` | Runtime 视角缓存；权威状态仍在 L3 存储 |
| `get_events` | 从 L3 事件表增量读取；未知类型映射为 `runtime.log` + `unmapped`，不静默丢弃 |
| `cancel_task` | 协作式取消；已收敛返回终态，未收敛返回 `CANCELLING` |
| `get_result` | 仅终态可用；否则 `TASK_NOT_FINISHED`（`retryable=True`） |
| `health_check` | 只读探测，不触发任务 |

### 3.3 超时与重试

- **超时**：OpenHands 复用 `AgentRunner` 的看门狗（进程树强杀）；DSH 新增独立看门狗，
  超时置 `FAILED` 并记录 `timed out after Ns`。两者都以“无终态事件即失败”为原则。
- **重试**：适配器只给出 `RuntimeError_.retryable` 判定；真正的重试/退避由 P3 Durable Task Engine
  执行。P2 不自行重试，避免重复执行。

### 3.4 任务上下文与 Session 关联

- `task_id`：调用方稳定 id（`TaskSpec.task_id`），同时作为存储主键。
- `runtime_session_id`：OpenHands = `run_id`；DSH = `sessionId`（session 事件到达前回退为 `run_id`）。
- 事件同时带 `task_id` + `run_id`，可与 P6 的请求追踪对齐。

## 4. 实现记录

| 模块 | 职责 | 关键点 |
| --- | --- | --- |
| `runtime/harness/runtime_adapter.py` | 协议、数据契约、错误、注册表 | 冻结接口；`RuntimeRegistry` 按名选择 + 默认回退 |
| `runtime/adapters/openhands/runtime_adapter.py` | OpenHands 七方法实现 | **包裹** `AgentRunner`，不复制执行循环；事件/状态从 store 读取 |
| `runtime/adapters/dsh/runtime_adapter.py` | DSH 七方法实现（实验性） | 复用 P1 的 headless JSONL 映射；`spawn` 可注入以便离线测试 |
| `runtime/harness/runtime_factory.py` | 配置选择 + 审计回退 | `runtime.adapter = openhands \| dsh`；不可用时回退默认并写审计 |

### 4.1 OpenHands 适配器为何不重写循环

`execute_task` 直接调用既有 `AgentRunner.start(...)`，因此继续享有：

- SDK conversation 构建与 `NeverConfirm/AlwaysConfirm` 策略；
- 墙钟看门狗与进程树强杀；
- 产物校验（`workspace_policy`）与 artifact 入库；
- 终态不可逆守卫（`failed -> completed` 被拒绝）；
- 协作式取消 + 硬停止。

适配器只新增：幂等登记、七方法视图、统一错误映射、事件读回。

### 4.2 DSH 适配器证据边界

- 只映射 P1 实际观察到的 JSONL 类型：`session` / `status` / `text` / `final`。
- 其他类型 → `runtime.log`（`unmapped: true`），不臆造 `tool.*` 事件。
- 未通过本适配器执行真实模型调用，故 `production-ready = false`。

## 5. 代码修改清单

### 5.1 新增文件

| 文件 | 说明 |
| --- | --- |
| `runtime/harness/runtime_adapter.py` | Protocol + 契约 + 注册表 |
| `runtime/adapters/openhands/runtime_adapter.py` | OpenHands 七方法适配器 |
| `runtime/adapters/dsh/__init__.py` | 实验包声明 |
| `runtime/adapters/dsh/runtime_adapter.py` | DSH 七方法适配器（EXPERIMENTAL） |
| `runtime/harness/runtime_factory.py` | 运行时选择与回退 |
| `tests/unit/test_runtime_adapter.py` | OpenHands 适配器 + 工厂测试 |
| `tests/unit/test_dsh_runtime_adapter.py` | DSH 适配器测试（假 spawn） |
| `tests/unit/test_runtime_contract_shared.py` | 两实现共享契约 + 双 Runtime 隔离 |

### 5.2 增量修改（均为可选参数，向后兼容）

| 文件:行 | 修改 | 作用 |
| --- | --- | --- |
| `runtime/sidecar/store.py:1581` | `add_task(..., *, task_id: str \| None = None)` | 允许使用调用方稳定 task_id；重复 id 直接返回既有行 |
| `runtime/harness/agent_runner.py:272` | `start(..., *, task_id=None, model=None, ...)` | 把调用方 task_id 与显式 model 传入现有执行循环 |
| `runtime/harness/agent_runner.py:288` | `model_override = str(model or saved.get("model") or "")` | 请求级 model 优先于 profile |
| `runtime/harness/agent_runner.py:314` | `add_task(..., task_id=task_id)` | 复用已登记任务行 |

> 既有调用点不传新参数时，行为与修改前完全一致。

## 6. 数据库迁移记录

- **无新增迁移。** 未修改 `SCHEMA_VERSION`，未新增表/列。
- `runtime/sidecar/store.py` 的改动只涉及 `add_task` 的 Python 参数与幂等分支。
- ⚠️ **版本差异（重要）**：侧线 `SCHEMA_VERSION = 21`，主线当前为 `22`。
  合入时必须把 §5.2 的两处补丁**应用在主线 v22 的 `store.py` / `agent_runner.py` 上**，
  不得用侧线文件整体覆盖主线，否则会回退 v22 迁移。

## 7. 测试结果

### 7.1 执行环境与方式

- Python：`3.12.14`；pytest `8.4.2`。
- 侧线在执行沙箱中无法创建临时目录/`.work`，因此测试在可写镜像
  `E:\ResearchForge\.work\p2tests` 中运行，`PYTHONPATH` 指向侧线源码
  （`E:\ResearchForge-V2-SideLine`）。**被测代码确为侧线源码**，仅工作目录不同。
- 全部为离线测试：无网络、无模型调用、无生产库。

### 7.2 P2 新增用例

```text
pytest tests/unit/test_runtime_contract_shared.py \
       tests/unit/test_runtime_adapter.py \
       tests/unit/test_dsh_runtime_adapter.py -q
=> 64 passed in 28.76s
```

覆盖：协议一致性、幂等登记、仅登记不执行、状态映射（9 态）、增量事件、
未知事件不丢弃、取消收敛、结果门禁、健康检查、错误映射
（`RUNTIME_START_FAILED` / `RUNTIME_SPAWN_FAILED` / `TASK_TERMINAL` / `RUNTIME_STALE` /
`TASK_NOT_FINISHED` / `TASK_UNKNOWN` / `INVALID_TASK_SPEC` / `PROJECT_UNKNOWN`）、
配置选择与审计回退、双 Runtime 事件隔离。

### 7.3 全量单元回归（侧线源码）

```text
pytest tests/unit -q
=> 353 passed, 13 failed, 1 skipped in 84.28s
```

13 个失败**全部**位于 `tests/unit/test_rc5_harness_reliability.py`。

### 7.4 基线对照（主线，同一批用例）

```text
cd E:\ResearchForge && pytest tests/unit/test_rc5_harness_reliability.py -q
=> 13 failed, 5 passed in 30.29s
```

失败集合与侧线完全一致 ⇒ **P2 改动未引入新的回归**；该模块缺陷为既有问题，不在 P2 范围。

### 7.5 事件契约

```text
pytest tests/contracts/test_event_contract.py::test_typescript_and_python_vocabularies_agree -q
=> 1 passed
```

`test_real_p0_logs_validate` 依赖 `workspaces/p0b-*` 证据目录（侧线未包含），
属环境缺失，**NOT VERIFIED**，与 P2 无关。

### 7.6 结果分级

| 项 | 结果 |
| --- | --- |
| 适配器单元测试 | PASS |
| Runtime 契约测试（两实现同一用例集） | PASS |
| 双 Runtime 共存/事件隔离（离线） | PASS |
| 异常与回退测试 | PASS |
| 真实模型执行（OpenHands / DSH） | NOT VERIFIED |
| 跨进程故障注入 / 断点续跑 | NOT VERIFIED（P3/P8） |

## 8. P2 需求逐条验收

| # | 任务书要求 | 状态 | 证据 |
| --- | --- | --- | --- |
| 1 | 统一 `AgentRuntime` 抽象 | PASS | `runtime/harness/runtime_adapter.py` |
| 2 | 保持既定接口契约 | PASS | 7 方法签名与设计文档一致，未增删 |
| 3 | 实现现有 OpenHands Runtime Adapter | PASS（离线） | `runtime/adapters/openhands/runtime_adapter.py` |
| 4 | 仅 P1 通过后实现生产可用 DSH Adapter | PARTIAL | 适配器已实现但标 EXPERIMENTAL；真实执行 NOT VERIFIED |
| 5 | 统一创建/执行/事件/取消/结果/健康 | PASS | 共享契约用例集 |
| 6 | 统一错误类型 | PASS | `RuntimeError_.code/retryable/task_id` |
| 7 | 统一超时与重试语义 | PASS（重试执行属 P3） | 两适配器看门狗 + `retryable` 判定 |
| 8 | 统一任务上下文与 Session 关联 | PASS | `task_id` ↔ `runtime_session_id` |
| 9 | 支持 Runtime 配置选择 | PASS | `runtime.adapter` setting + factory |
| 10 | 保留原 Runtime 回退能力 | PASS | 工厂健康回退 + 审计记录 |

> 业务层依赖检查：新增代码未让 `runtime/thesis/*`、`runtime/research/*` 导入任何 Runtime 内部模块；
> DSH 私有调用仅存在于 `runtime/adapters/dsh/`。

## 9. 风险登记（P2 增量）

| ID | 风险 | 影响 | 等级 | 应对 |
| --- | --- | --- | --- | --- |
| R-P2-01 | 侧线与主线 schema 版本差（21 vs 22） | 错误合并会回退迁移 | **高** | 仅以补丁形式合并两处可选参数；禁止整文件覆盖 |
| R-P2-02 | DSH 适配器未经真实模型复现 | 误判可用性 | 高 | 保持 EXPERIMENTAL；P3 前补真实调用验收 |
| R-P2-03 | `execute_task` 依赖 `AgentRunner` 的取消收敛 | 极端情况下任务悬挂 | 中 | `cancel_task` 超时后返回 `CANCELLING`；P3 接管恢复 |
| R-P2-04 | `resume=True` 无真正 checkpoint | 重复执行风险 | 中 | 明确为“新 attempt”；断点续跑留 P3 |
| R-P2-05 | `TaskSpec.tool_grants` 未强制 | 工具权限与期望不符 | 中 | P4/P5 在工具注册层强制；当前仅登记 |
| R-P2-06 | 事件读取强依赖 store | 无 store 环境不可用 | 低 | 契约本就要求 L3 持久化；文档已注明 |
| R-P2-07 | 既有 RC5 可靠性测试 13 项失败 | 干扰回归判断 | 中 | 已有基线对照；单独排期修复，不混入 P2 |

## 10. 回滚方案

1. 删除 4 个新增运行时模块与 3 个新增测试文件（§5.1）。
2. 回退 `runtime/sidecar/store.py#add_task` 到无 `task_id` 参数的版本。
3. 回退 `runtime/harness/agent_runner.py#start` 的 `task_id` / `model` 两个可选参数与 `model_override` 表达式。
4. 无数据库回滚动作（未改 schema）。
5. 回退后默认路径仍为原 OpenHands 实现，RC9 主线不受影响。

## 11. 合入建议

- 以**补丁**而非整目录合并，避免覆盖主线 v22 迁移与 RC9 正在开发的 store 逻辑。
- 合入前在主线执行一次：
  `pytest tests/unit/test_runtime_contract_shared.py tests/unit/test_runtime_adapter.py tests/unit/test_dsh_runtime_adapter.py tests/integration/test_agent_profile.py -q`
- 合入后默认 `runtime.adapter` 仍应留空或为 `openhands`。
- 未经负责人批准，不将 `dsh` 设为默认，不删除 OpenHands。

## 12. 下一步（P3 建议）

1. Durable Task Engine：在既有 `tasks` / `runs` / `events` 上补 checkpoint、幂等执行与恢复，
   **不重建**任务系统。
2. 为 `RuntimeError_.retryable` 落地退避策略与最大重试次数（含超时/取消）。
3. 用真实模型各跑一次 OpenHands 与 DSH 适配器，把 §7.6 的两个 `NOT VERIFIED` 项转为可判定结果。
4. 修复 `test_rc5_harness_reliability.py` 的 13 项既有失败（独立变更，避免与 P3 混淆）。

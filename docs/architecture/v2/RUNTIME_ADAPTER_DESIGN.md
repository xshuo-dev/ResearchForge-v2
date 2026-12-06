# RUNTIME ADAPT — Agent Runtime 适配层设计

> 归属：`docs/architecture/v2/` · 上游：`ARCHITECTURE_BASELINE_V2.md`、`ARCHITECTURE_V2.md`、`COMPONENT_RESPONSIBILITY.md`
> 状态：设计稿（Design）。**未落地实现，标 `NOT VERIFIED`。** 审计日期：2026-11-26。

## 1. 目标与边界

**目标**：在 L2（Agent Runtime Layer）与 L3（编排治理层）之间定义**唯一耦合点** `AgentRuntime`，
使 ResearchForge 可替换底层 Harness（首选 DSH，当前保留 OpenHands 作为过渡实现），
且**不重写 Agent Runtime**、不破坏现有科研能力。

**边界（必须遵守）**：

- ResearchForge 的科研领域代码**只依赖 `AgentRuntime` 接口**，不 import 任何 Runtime 内部模块。
- Runtime 实现（OpenHands / DSH）**只实现该接口**，不反向依赖 ResearchForge 领域类型。
- 接口层只承载**任务执行语义**（创建/执行/查询/取消/结果/健康），不承载科研业务语义。
- 领域工具（ClaimVerifier、DOI、PDF、Word）**不升级为 Agent**，仍作为 Runtime 可调用的工具。

## 2. AgentRuntime 接口（7 方法）

统一定义于 Python 侧（`runtime/harness/runtime_adapter.py`，新增），供 L3/L4 调用。

```python
class AgentRuntime(Protocol):
    def create_task(self, spec: TaskSpec) -> TaskHandle: ...
    def execute_task(self, task_id: str, *, resume: bool = False) -> str: ...
    def get_task_status(self, task_id: str) -> RuntimeStatus: ...
    def get_events(self, task_id: str, *, after_seq: int = 0, limit: int = 200) -> list[RuntimeEvent]: ...
    def cancel_task(self, task_id: str, *, reason: str = "") -> RuntimeStatus: ...
    def get_result(self, task_id: str) -> TaskResult: ...
    def health_check(self) -> RuntimeHealth: ...
```

**语义约束**：

| 方法 | 关键约束 |
| --- | --- |
| `create_task` | 幂等：同 `task_id` 重复调用返回既有 handle，不重复创建。仅登记，不执行。 |
| `execute_task` | 返回任务句柄/运行 ID；`resume=True` 时从最近 checkpoint 续跑。 |
| `get_task_status` | 返回 Runtime 视角状态，与 L3 持久化状态**分离**，以 L3 为准。 |
| `get_events` | 增量拉取，`after_seq` 单调递增，供 L3 落库与前端实时流。 |
| `cancel_task` | 协作式取消，需确认 Runtime 已收敛；未收敛时返回 `CANCELLING`。 |
| `get_result` | 仅任务完成后可用，返回结构化结果 + 产物引用，不含隐私明文（见安全设计）。 |
| `health_check` | 探测 Runtime 存活、模型适配可用性、工具/MCP 注册状态，不触发任务。 |

## 3. 数据契约

```python
@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    project_id: str
    task_type: str            # literature | planning | writing | review | analysis | ...
    prompt: str
    agent_id: str | None
    model_profile: ModelProfile | None
    tool_grants: tuple[str, ...]      # MCP/工具白名单
    sandbox: SandboxPolicy
    depends_on: tuple[str, ...]
    meta: dict[str, Any]

@dataclass(frozen=True)
class RuntimeEvent:
    seq: int; task_id: str; kind: str; payload: dict; created_at: datetime

@dataclass(frozen=True)
class RuntimeStatus:
    task_id: str; state: str; runtime_session_id: str; progress: float
    checkpoint: dict; error: str | None; updated_at: datetime

@dataclass(frozen=True)
class RuntimeHealth:
    available: bool; runtime: str; version: str
    modules: dict[str, bool]   # llm, tools, skills, mcp, session
    detail: str

@dataclass(frozen=True)
class TaskResult:
    task_id: str; ok: bool; artifacts: tuple[str, ...]
    usage: UsageStats; error: str | None; finished_at: datetime

@dataclass(frozen=True)
class RuntimeCapabilities:
    supports_streaming: bool; supports_checkpoint: bool; supports_cancel: bool
    supports_multi_agent: bool; supports_skills: bool; supports_mcp: bool
    max_concurrency: int

@dataclass(frozen=True)
class RuntimeError:
    code: str; message: str; retryable: bool; task_id: str | None
```

## 4. 实现策略：OpenHands → DSH 过渡

采用**适配器模式**，保持单一接口、双实现：

- **`OpenHandsRuntimeAdapter`**（过渡，默认）：包裹现有 `runtime/adapters/openhands/adapter.py`
  中基于 `openhands.sdk.LLM/Agent` 的执行循环，将其调用收敛到 7 方法语义。
  现网基线：OpenHands SDK 仅在 `runtime/adapters/openhands/adapter.py:127` 引入，
  已由 `runtime/costguard/guarded_llm.py` 的 `GuardedLLM` 包裹，`bootstrap.py` 负责导入前环境重定向。
- **`DSHRuntimeAdapter`**（目标，P1 验证通过后才启用）：通过 sidecar HTTP（loopback，
  `X-RF-Token` + `hmac.compare_digest`，`runtime/sidecar/server.py:1323`）驱动 DSH 执行循环，
  将 DSH 的会话/工具/事件映射到上述契约。

**切换规则**：

1. 通过配置项选择 `runtime.adapter = openhands | dsh`，**不改业务代码**。
2. 默认仍为 `openhands`，DSH 仅在 P1 集成探测（版本锁定 + 双 Runtime 隔离）通过后升为默认。
3. **在 P1 通过前，DSHAdapter 不得标记为 production-ready。**

## 5. 映射关系（现有代码 → 接口）

| 接口方法 | 现有实现落点 | 处理方式 |
| --- | --- | --- |
| `create_task` | `runtime/supervisor/state.py` `TaskState` + `tasks`/`runs` 表 | 复用，扩展字段对齐 |
| `execute_task` | `runtime/harness/orchestrator.py`、`runtime/adapters/openhands/adapter.py` | 收敛为适配层方法 |
| `get_task_status` | `runtime/supervisor/state.py`（状态机 `ALLOWED` 迁移） | 复用 + 分离 Runtime 态 |
| `get_events` | `events` 表 / OpenHands 事件 | 落库 + 增量流 |
| `cancel_task` | `runtime/supervisor/state.py`（cancelled/failed_cancellation） | 复用 + 协作式收敛 |
| `get_result` | `artifacts` 表、`llm_call_log` | 复用，结构化产物引用 |
| `health_check` | sidecar 存活、模型适配可用性 | 新增，只读探测 |

## 6. 约束与不变量

- **不重写 Agent Runtime**：本层仅做接口收敛与适配，不重写执行循环本体。
- **状态权威在 L3**：Runtime 状态是缓存视图，持久化状态以 Durable Task Engine 为准。
- **可观测性**：每次调用生成 `request_id`，贯通 RF 请求日志 / DSH 执行日志 / 供应商调用记录三层。
- **安全不降级**：工具授权、沙箱策略、密钥处理沿用 DSH/现有安全边界，见 `SECURITY_ARCHITECTURE.md`。
- **不引入模型绑定**：`TaskSpec.model_profile` 为空时回退 L3 模型网关默认策略。

## 7. 测试方案

| 测试 | 范围 | 验收 |
| --- | --- | --- |
| 接口契约测试 | 7 方法签名、幂等、增量事件 | 两实现共享同一用例集通过 |
| 状态映射测试 | Runtime 态 ↔ 持久化态一致性 | 无漂移 |
| 取消收敛测试 | cancel 后任务可收敛 | 无悬挂任务 |
| 健康探测测试 | 模块可用性正确反映 | 无假阳性 |
| 双实现一致性测试 | openhands / dsh 同任务同结果 | 差异为 0 或已声明 |

> 以上测试**未执行**，当前标 `NOT VERIFIED`。

## 8. 风险

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| DSH 版本漂移导致契约失效 | 适配层破坏 | P1 版本锁定 + 契约测试 |
| OpenHands→DSH 迁移期行为差异 | 科研输出不稳定 | 双 Runtime 并存、默认仍 OpenHands |
| 事件/checkpoint 语义不一致 | 续跑失败 | 以 L3 持久化为准，Runtime 只读 |
| 适配层膨胀成新耦合 | 违背解耦目标 | 禁止领域代码 import Runtime 内部 |

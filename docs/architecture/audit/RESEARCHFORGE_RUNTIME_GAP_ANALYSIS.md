# ResearchForge — Runtime Gap Analysis

- **审计日期**：2026-11-27
- **审计模式**：READ-ONLY
- **比较对象**：`E:\ResearchForge` 与 `E:\ResearchForge-V2-SideLine`
- **总体判定**：`PARTIAL`

## 1. 一句话结论

侧线已经写出有价值的 Runtime 抽象层和实验性 DSH Adapter，但生产执行链仍然是
`Sidecar -> AgentRunner -> OpenHands SDK`；`DagScheduler` 也直接调用 `AgentRunner`。
因此“统一 Runtime 契约”在代码中存在，在**生产任务生命周期中尚未成立**。

## 2. Runtime 分层现状

### 2.1 侧线已实现的接口

`runtime/harness/runtime_adapter.py:170` 定义七方法协议：

```text
create_task(spec)
execute_task(task_id, *, resume=False, context=None)
get_task_status(task_id)
get_events(task_id, *, after_seq=0, limit=200)
cancel_task(task_id, *, reason="")
get_result(task_id)
health_check()
```

配套对象包括 `TaskSpec`、`TaskHandle`、`RuntimeStatus`、`RuntimeEvent`、
`TaskResult`、`RuntimeHealth` 和 `RuntimeError_`。

`runtime/harness/runtime_factory.py` 提供：

- `build_runtime()`：按配置构造运行时；
- `default_registry()`：注册 `openhands` 与 `dsh`；
- 默认 runtime 仍为 OpenHands；
- 不可用时可回退默认并记录审计。

### 2.2 侧线已有 Adapter

| Adapter | 文件 | 现状 |
| --- | --- | --- |
| OpenHands | `runtime/adapters/openhands/runtime_adapter.py` | 包装既有 `AgentRunner`，离线契约测试存在 |
| DSH | `runtime/adapters/dsh/runtime_adapter.py` | 实验性 headless JSONL；未接 ACP；未做真实模型复现 |

## 3. 生产接线缺口

### 3.1 Sidecar 直接构造具体实现

```text
runtime/sidecar/server.py:132   self.agent = AgentRunner(...)
runtime/sidecar/server.py:162   self.dag = DagScheduler(store, self.agent)
```

`server.py` 没有使用 `runtime_factory`，也没有持有 `AgentRuntime` 协议对象。

### 3.2 AgentRunner 直接绑定 OpenHands

```text
runtime/harness/agent_runner.py:21    from runtime.adapters.openhands.adapter import ...
runtime/harness/agent_runner.py:233   adapter_factory = OpenHandsRuntimeAdapter
```

这意味着：

- `AgentRunner` 仍是 OpenHands 的业务级包装器，而不是真正的 runtime-neutral facade；
- 更换 Runtime 仍需修改 `AgentRunner`；
- `OpenHandsAgentRuntime` 当前是“包在 AgentRunner 外面”的第二层，生产路径不经过它。

### 3.3 DagScheduler 直接调用 AgentRunner

```text
runtime/harness/dag_scheduler.py:506   return self.agent.start(...)
```

`DagScheduler` 不认识 `AgentRuntime`，也不调用 `create_task` / `execute_task`。
因此 OpenHands 与 DSH 不可能在现有生产 DAG 中按同一生命周期调度。

### 3.4 DurableTaskEngine 未接入生产

`runtime/harness/durable.py:324` 定义 `DurableTaskEngine`，但生产模块中没有实例化点。
`rg` 只找到定义与测试引用，未发现 `server.py`、`agent_runner.py`、`dag_scheduler.py`
创建该引擎。

**结论**：P3 的持久化能力是“独立引擎 + 测试”，不是“生产任务生命周期”。

## 4. DSH 接入审计

### 4.1 Adapter 实际协议

侧线 Adapter 默认：`profile = "headless"`（`runtime_adapter.py:67`）。

启动命令：

```text
node --import tsx/esm apps/cli/src/bin.ts \
  --profile headless [--patch ...] [--session-id ...] <prompt> --json
```

实现使用 `subprocess.Popen`（`:122-133`），事件只识别：

- `session`
- `status`
- `text`
- `final`

未知事件写成 `runtime.log`，并标记 `unmapped: true`（`:494,760,802`）。

### 4.2 ACP 能力

本机安装的 `@deepseek-ai/dsh@0.1.5-rc.1` README 明确支持：

```text
dsh --profile acp
```

ACP SDK schema 包含 `session/new`、`session/resume`、`session/prompt`、
`session/cancel` 等核心方法。

但侧线 Adapter：

- 没有 import `agent-client-protocol`；
- 没有 JSON-RPC ACP client；
- 没有 `session/new` / `session/resume` / `session/prompt` / `session/cancel` 调用；
- 没有 ACP 事件到 `RuntimeEvent` 的映射。

**判定：DSH Adapter 的真实 ACP 调用为 `NOT VERIFIED`；当前是 headless 子进程适配器。**

### 4.3 版本与部署缺口

- P1 探针记录 DSH `0.2.3-alpha.2`、commit `4b399c39`、隔离 Node `v24.22.3`。
- 系统全局安装是 `@deepseek-ai/dsh@0.1.5-rc.1`。
- 系统 Node 为 `v24.15.0`，不满足源检查出要求的 `^24.22.3`。
- Adapter 使用 source checkout 中的 `apps/cli/src/bin.ts`，不是系统 `dsh` 命令。

这说明 Adapter 的部署前提尚未产品化：版本、Node、源码目录和 profile 都未形成稳定安装契约。

## 5. 任务生命周期差异

| 能力 | 主线生产 | 侧线契约/测试 | 判定 |
| --- | --- | --- | --- |
| create task | `AgentRunner.start` | `AgentRuntime.create_task` | `PARTIAL` |
| execute | 直接启动 OpenHands | `execute_task` + 可选 resume | `PARTIAL` |
| status | `tasks`/`runs` store | `get_task_status` | `PARTIAL` |
| events | `events` 表 | `get_events` | `PARTIAL` |
| cancel | `AgentRunner.cancel` | `cancel_task` | `PARTIAL` |
| result | artifacts + run 记录 | `get_result` | `PARTIAL` |
| health | 无统一 runtime health | `health_check` | 侧线新增 |
| checkpoint/recovery | 无 P3 生产接线 | `DurableTaskEngine` | 侧线新增但未接线 |
| ACP session | 无 | 无 | `NOT VERIFIED` |

## 6. OpenHands / DSH 统一生命周期判定

**判定：`PARTIAL`。**

- 在离线测试中，两个 Adapter 通过同一套契约用例；
- 在生产 Sidecar/DAG 中，两者没有统一调度路径；
- 生产仍只使用 OpenHands；
- DSH 的真实模型执行、ACP、Session 持久化和事件对账均未在该 Adapter 中验证；
- `DurableTaskEngine` 没有成为任一 Runtime 的生产生命周期权威。

## 7. 目标架构建议

```text
ResearchForge Core
  Project / Workflow / DAG / Evidence / Thesis
            |
            v
   AgentRuntime Contract
   (create/execute/status/events/cancel/result/health)
            |
   +--------+---------+
   |                  |
OpenHands Adapter   DSH Adapter
   |                  |
AgentRunner      ACP client / headless
   |                  |
OpenHands SDK    DSH process
            |
            v
   DurableTaskEngine
   (checkpoint / idempotency / recovery / replay)
```

关键不变量：

1. Domain/DAG 只依赖 `AgentRuntime`，不 import 具体 Adapter。
2. `DurableTaskEngine` 是任务生命周期权威，Adapter 只执行并报告事件。
3. DSH 通过 ACP 或明确的 headless 子协议接入，不直接依赖内部 TypeScript 模块。
4. Main SQLite 是业务权威；Runtime session 只是执行状态。
5. DSH 不可用时，OpenHands 或 Native/fallback 路径必须可继续。
6. 真实模型/API 测试与离线契约测试分开报告。

## 8. 风险矩阵

| 风险 | 等级 | 说明 | 缓解 |
| --- | --- | --- | --- |
| 生产仍绑定 OpenHands | 高 | 无法证明 Runtime 可替换 | 先接线 `AgentRuntime`，再加 feature flag |
| DSH 只验证 headless | 高 | 不能宣称 ACP 能力 | 实现 ACP client 并做真实 stdio 测试 |
| 任务生命周期分裂 | 高 | `DurableTaskEngine` 与 `AgentRunner` 双权威 | 明确唯一状态权威，禁止双写 |
| 侧线测试桩过期 | 中 | P2/RC5.1 假失败掩盖真实回归 | 先修 fixtures，再跑全量 |
| DSH 版本漂移 | 中 | 0.1.5 与 0.2.3 行为不同 | 锁定版本、Node、profile 和启动协议 |
| 整树覆盖 | 高 | 丢失主线 ReleaseService 等能力 | 只做逐文件/逐 hunk 移植 |

## 9. Runtime Gap 验收矩阵

| 项 | 判定 | 证据 |
| --- | --- | --- |
| Runtime 契约存在 | `PASS` | `runtime_adapter.py:170` |
| Adapter 工厂存在 | `PASS` | `runtime_factory.py` |
| 生产使用 Runtime 契约 | `FAIL` | `server.py:132,162` 直接构造 |
| DAG 使用 Runtime 契约 | `FAIL` | `dag_scheduler.py:506` 直接 `agent.start` |
| DSH headless 映射 | `PARTIAL` | 仅 4 类事件，未知降级 |
| DSH ACP | `NOT VERIFIED` | Adapter 未调用 ACP |
| DSH 真实模型执行 | `NOT VERIFIED` | 未在本 Adapter 复现 |
| Durable engine | `PARTIAL` | 54 项指定测试通过；扩展套件 1 失败；未接线 |
| 双 Runtime 生产隔离 | `FAIL` | 生产默认仍只有 OpenHands |
| Native/fallback 连续执行 | `NOT VERIFIED` | 没有生产接线与真实切换测试 |

**最终判定：Runtime 抽象“已设计并局部实现”，Runtime 产品能力“未完成”。**

## 10. 测试后漂移

本报告的测试证据对应快照：

```text
durable.py                         E649B51A...0146
dsh/runtime_adapter.py             8C1FE0E3...C75A
```

审计结束复核时侧线已变为：

```text
durable.py                         6BF627BB...B592C
dsh/runtime_adapter.py             E57AC910...CA4
```

已检查 diff：漂移只增加 checkpoint 事件哈希重算和失败 attempt 计数；DSH 仍为
headless JSONL，没有 ACP。由于未对漂移后代码重跑测试，该状态为 `NOT VERIFIED`。

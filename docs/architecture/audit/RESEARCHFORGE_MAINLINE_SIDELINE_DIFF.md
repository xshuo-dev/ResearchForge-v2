# ResearchForge — 主线与 V2-SideLine 差异审计

- **审计日期**：2026-11-27（Asia/Shanghai）
- **审计模式**：READ-ONLY（仅新增本目录四份审计报告）
- **主线**：`E:\ResearchForge`
- **侧线**：`E:\ResearchForge-V2-SideLine`
- **分支**：`fix/thesis-workspace-delivery-rc1`
- **HEAD**：`ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
- **RC1 基线**：`02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（两棵树均确认仍为祖先）
- **总体结论**：**`PARTIAL`。主线是唯一产品主线；侧线 P2/P3 是可评估的实验成果，但当前不可整树合并。**

> **审计限制（必须先读）**：侧线在本次审计期间被持续修改。`runtime/sidecar/store.py`、`runtime/harness/durable.py` 和迁移测试至少发生两次变化；因此本报告同时区分“历史已测试快照”和“最终测试快照”。任何在此后发生的侧线改动均为 `NOT VERIFIED`。

> **测试后漂移（2026-11-27 22:57 复核）**：侧线又在测试快照之后修改了
> `runtime/harness/durable.py`（93,399 bytes，`6BF627BB...B592C`）与
> `runtime/adapters/dsh/runtime_adapter.py`（33,435 bytes，`E57AC910...CA4`），
> 未跟踪条目从 124 增至 129。漂移内容为 checkpoint 哈希重算与失败 attempt 计数；
> DSH 仍为 headless，未引入 ACP。由于未在漂移后重跑全量测试，这些新改动标为 `NOT VERIFIED`。
> `store.py` 与迁移测试的 SHA-256 未变，Schema 探针仍对当前 store 有效。

## 1. 结论摘要

| 结论项 | 判定 | 依据 |
| --- | --- | --- |
| 主线产品能力 | `PASS` | 任务/运行/事件、DAG、OpenHands 执行、成本防护、项目与证据领域服务均在主线 |
| 侧线 P1 DSH 探针 | `PASS（历史探针）` | `ResearchForge-P1-Probe` 记录真实 headless 模型调用 |
| 侧线 P2 离线契约（历史 v22 快照） | `PASS` | 64/64 通过 |
| 侧线 P2 当前快照 | `FAIL` | 57/64；7 项均为测试桩签名不匹配 |
| 侧线 P3 指定 54 项（最终快照） | `PASS` | 54/54 通过 |
| 侧线 P3 扩展持久化套件 | `FAIL` | `test_durable_cross_attempt.py` 7 项中 1 项失败 |
| 侧线全量单元测试 | `FAIL` | 392 passed / 26 failed / 1 skipped（排除 PDF 收集失败） |
| DSH Adapter 真实 ACP | `NOT VERIFIED` | Adapter 仍使用 headless JSONL，不调用 ACP |
| 侧线独立完整产品执行 | `PARTIAL` | Python runtime 可从完整临时镜像运行；检出本身缺少产品目录 |
| 当前整树合并安全性 | `FAIL` | 侧线删除 2,504 个已跟踪路径、缺少 ReleaseService，且测试未绿 |

## 2. 工作区快照

### 2.1 Git 状态

| 项 | 主线 | 侧线 |
| --- | --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` | 同左 |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` | 同左 |
| RC1 祖先检查 | `PASS` | `PASS` |
| 已修改跟踪文件 | 21 | 18 |
| 未跟踪条目 | 138 | 124 |
| 已删除跟踪路径 | 0 | 2,504 |
| 新增跟踪文件 | 0 | 0 |
| Git 关系 | 独立仓库 | 独立 `.git`，不是 linked worktree |

侧线的 2,504 条删除主要是“部分检出”造成的，不应通过 `git add -A` 或整树复制处理。侧线 `apps/`、`deploy/`、`requirements.lock.txt`、`third_party/licences`、`runtime/ops/release.py` 均不存在。

### 2.2 最终侧线代码快照

最终测试镜像：`C:\Users\<user>\AppData\Local\Temp\rf_side_final_fab67008`

| 文件 | 长度 | SHA-256 |
| --- | ---: | --- |
| `runtime/sidecar/store.py` | 156,535 | `F2E1A58E3F6B93500454B582A6A93CBB179F7333EFB7ADBC23D74FBF0050F3EA` |
| `runtime/harness/durable.py` | 92,424 | `E649B51A63E5AD47BE9FC2B5BF8954B1C4979F63D3E2C56841E03579C95F0146` |
| `runtime/adapters/dsh/runtime_adapter.py` | 32,660 | `8C1FE0E36D4EBD916D9CCA78FE3E4740AF650A1EFBCE877203345F835C08C75A` |
| `runtime/harness/runtime_adapter.py` | 7,818 | `5769998912EB4A6EC8015A3C9AC0938E24ACBB5B18988302DFCB1EAA2A9603F2` |
| `runtime/harness/runtime_factory.py` | 4,739 | `2043F2E6CF8397A67913E74B1C2030D979758B49A2BF58FC5EF6AA2E5D0D3C88` |
| `tests/integration/test_durable_migration.py` | 5,842 | `930BB2F7169707E983E291302AE798977D4DA5D1FFE0A55BCF93EE37947581AD` |

## 3. 能力差异矩阵

| 能力 | 主线 | 侧线新增/差异 | 判定 |
| --- | --- | --- | --- |
| Agent 执行 | `AgentRunner` + OpenHands SDK | 增加七方法 `AgentRuntime` 契约、工厂、OpenHands 包装器 | 侧线更抽象，但未接线 |
| Runtime 选择 | 无统一选择层 | `RuntimeRegistry` + `runtime_factory.py` | 仅侧线 |
| DSH Adapter | 无 | 实验性 headless JSONL Adapter | 仅侧线，ACP 未验证 |
| 任务/运行/事件 | `tasks` / `runs` / `events` | 继续复用，并增加持久化引擎 | 主线有基础，侧线有扩展 |
| DAG | `DagScheduler` 直接调用 `AgentRunner.start()` | 同样直接调用，未切换为 Runtime 契约 | 两树均存在直接绑定 |
| 持久化任务引擎 | 无 `runtime/harness/durable.py` | 状态机、Checkpoint、幂等、租约、Replay | 仅侧线 |
| 成本防护 | `CostGuard`、审计、预算 | 主线能力保留在侧线，但 P3 未接线 | 主线完整 |
| 项目/证据/文献/论文服务 | 主线完整 | 侧线代码保留大部分领域服务 | 主线为准 |
| Release/备份恢复 | `runtime/ops/release.py`、`backup_runs`、release 路由 | **缺失** `runtime/ops/release.py` 与 release 路由 | 侧线回退 |
| 数据库版本 | v22：`backup_runs` | v23：P3 表 + 收敛补丁 | 必须单独迁移 |
| PDF 测试依赖 | 缺 `reportlab` | 同样缺 `reportlab` | 环境问题，不是代码差异 |

## 4. Runtime 架构差异

### 4.1 侧线已有的抽象

- `runtime/harness/runtime_adapter.py:170` 定义七方法 `AgentRuntime` 协议。
- `runtime/harness/runtime_adapter.py:195` 定义 `RuntimeRegistry`。
- `runtime/harness/runtime_factory.py:32` 构造 OpenHands Adapter，`:52` 构造 DSH Adapter。
- `runtime/adapters/openhands/runtime_adapter.py:92` 提供 `OpenHandsAgentRuntime`。
- `runtime/adapters/dsh/runtime_adapter.py:136` 提供实验性 `DSHAgentRuntime`。

### 4.2 关键事实：生产路径没有使用抽象

- 侧线 `runtime/sidecar/server.py:132` 仍直接构造 `AgentRunner(...)`。
- 侧线 `runtime/sidecar/server.py:162` 仍直接构造 `DagScheduler(store, self.agent)`。
- 侧线 `runtime/harness/agent_runner.py:21` 直接 import 具体 `OpenHandsRuntimeAdapter`。
- 侧线 `runtime/harness/agent_runner.py:233` 将 `OpenHandsRuntimeAdapter` 作为默认工厂。
- 侧线 `runtime/harness/dag_scheduler.py:506` 直接调用 `self.agent.start(...)`。
- `rg` 未发现生产模块 import `runtime_factory` 或 `RuntimeRegistry`；`DurableTaskEngine` 也只在 `durable.py` 自身定义，没有被生产 server/DAG 引用。

**结论**：侧线 P2 是“契约层和测试层已存在”，不是“生产执行路径已完成迁移”。

## 5. DSH 结论

1. 侧线 DSH Adapter 的默认 profile 是 `headless`，不是 `acp`
   （`runtime/adapters/dsh/runtime_adapter.py:67`）。
2. Adapter 通过 `subprocess.Popen` 启动：
   `node --import tsx/esm apps/cli/src/bin.ts --profile headless ... --json`
   （`runtime_adapter.py:81-93,122-133`）。
3. 事件只映射 `session` / `status` / `text` / `final`；未知事件降级为
   `runtime.log` 并带 `unmapped: true`（同文件 `:494,760,802`）。
4. 已安装 DSH `0.1.5-rc.1` 明确支持 `dsh --profile acp`
   （`C:\Users\<user>\AppData\Roaming\npm\node_modules\@deepseek-ai\dsh\README.md`），
   ACP 方法包含 `session/new`、`session/resume`、`session/prompt`、`session/cancel`；
   但侧线 Adapter 没有调用这些方法。

**判定**：DSH 本身具备 ACP 入口；**DSH Adapter 的真实 ACP 调用为 `NOT VERIFIED`**。

## 6. 侧线 P2/P3 测试证据

### 6.1 历史 v22 快照

历史完整镜像 `C:\Users\<user>\AppData\Local\Temp\rf_side_complete_e71b26c8`：

| 套件 | 结果 |
| --- | --- |
| P2 契约 | `64 passed` |
| P3 指定套件 | `54 passed` |
| RC5.1 | `13 failed, 5 passed` |
| 全量 unit（排除 PDF） | `18 failed, 378 passed, 1 skipped` |

这说明 P2/P3 的“历史 v22 离线验收”确实曾经可复现，但它不是当前侧线状态，也不包含后来新增的持久化测试。

### 6.2 最终侧线快照

测试镜像 `rf_side_final_fab67008`：

| 套件 | 命令摘要 | 结果 |
| --- | --- | --- |
| P2 | 3 个 runtime 测试文件 | `7 failed, 57 passed` |
| P3 指定 54 项 | 5 个 durable unit + runtime integration + migration | `54 passed` |
| P3 扩展 | `test_durable_cross_attempt.py` | `1 failed, 6 passed` |
| RC5.1 | `test_rc5_harness_reliability.py` | `13 failed, 5 passed` |
| 全量 unit（排除 PDF） | `pytest tests/unit` | `26 failed, 392 passed, 1 skipped` |
| PDF 收集 | `test_pdf_extractor.py` | `ModuleNotFoundError: reportlab` |

失败原因分类：

- P2 的 7 项失败：测试桩 `FakeRunner.start()` 缺少 Adapter 新传入的
  `resume_context` / `resume_existing`，不是生产代码执行失败。
- RC5.1 的 13 项失败：测试桩 `FakeAgentRunner.start()` 缺少
  `dag_id` / `agent_name`，Schedule 调用变为 `TypeError`，DAG 节点因此失败。
- P3 扩展失败：`test_same_effect_key_is_not_duplicated_by_attempt` 期望恢复后状态为
  `pending`，实际为 `unknown`；这是测试契约与当前对账语义不一致。
- 5 项 `test_research_stage` 失败：环境缺少 `matplotlib`。
- PDF 收集失败：环境缺少 `reportlab`。

## 7. 主线基线与回归

主线临时镜像 `rf_main_complete_e4e68d14` 与 live 关键文件 SHA-256 一致：

| 套件 | 结果 |
| --- | --- |
| RC5.1 专项 | `18 passed` |
| 全量 unit（排除 PDF） | `297 passed, 5 failed, 1 skipped` |
| PDF 收集 | `ModuleNotFoundError: reportlab` |

5 项失败均为 `test_research_stage.py`，首要失败已确认是
`matplotlib is unavailable: ModuleNotFoundError`，属于可选依赖环境问题，不是 RC5.1 回归。

## 8. 十个必答问题

| # | 问题 | 结论 |
| --- | --- | --- |
| 1 | 侧线 P2 哪些功能主线已具备？ | OpenHands 执行、AgentRunner、tasks/runs/events、DAG、取消、重试/退避、成本防护、MCP/Skills 及领域服务均在主线 |
| 2 | 哪些功能仅存在于侧线？ | `AgentRuntime` 七方法契约、Registry/Factory、OpenHands 包装器、实验性 DSH Adapter、`DurableTaskEngine`、P2/P3 测试与 v23 durable schema |
| 3 | 侧线是否真正能够独立执行？ | `PARTIAL`。完整临时镜像可运行 Python runtime 测试；检出缺少 `apps/`、`deploy/` 等，当前测试未绿 |
| 4 | DSH Adapter 是否具备真实 ACP 调用能力？ | `NO`。Adapter 使用 headless JSONL；ACP 入口存在于 DSH，但适配器未调用，`NOT VERIFIED` |
| 5 | OpenHands 和 DSH 是否使用统一任务生命周期？ | `PARTIAL`。两者实现同一七方法契约；生产 server 与 durable engine 未接入该契约 |
| 6 | 是否存在 AgentRunner 直接绑定 Runtime 的路径？ | `YES`。`agent_runner.py` 直接 import/default OpenHands，`server.py` 直接构造 `AgentRunner` |
| 7 | P3 能否直接在侧线继续开发？ | 只能作为实验分支继续；不能作为产品主线继续。必须先冻结快照、恢复测试绿，或按主 line 受控移植 |
| 8 | 如何安全增量迁移到主线？ | 先冻结；先移植契约/包装器/测试；再单独做主线 v23 迁移；再移植 durable engine；最后接线并保留 ReleaseService |
| 9 | 哪些数据库迁移必须单独处理？ | 主线 v22 `backup_runs` 与侧线 v22 durable 表撞号；必须保留主线 v22，新增主线 v23 收敛迁移，不可整文件覆盖 `store.py` |
| 10 | 当前最安全的下一步是什么？ | 不合并、不整树复制。冻结侧线快照，先修复/对齐 P2/P3 测试和迁移套件，再开受控主线移植 |

## 9. 风险结论

- **整树复制风险：FAIL**。侧线缺少 2,504 个已跟踪路径，整树复制会丢失主线产品文件。
- **`store.py` 覆盖风险：FAIL**。侧线缺少主线 ReleaseService 所需的 Python 方法与路由。
- **迁移撞号风险：高**。主线 v22 与侧线历史 v22 语义不同；当前侧线已用 v23 收敛，但主线尚未升级。
- **生产运行时切换风险：高**。Adapter 未接线、DSH 未复现真实 ACP、DurableTaskEngine 未接入生产。
- **审计结论风险：中**。侧线仍在被编辑；本报告只对注明的快照负责。

**最终判定：主 line 保持产品权威；侧线为实验成果；当前不可整树合并。**

# ResearchForge — Next Phase Recommendation

- **审计日期**：2026-11-27
- **审计模式**：READ-ONLY
- **总体建议**：**不合并、不整树复制、不切换 Runtime；先冻结侧线，再受控移植。**

## 1. 决策

1. **主线 `E:\ResearchForge` 继续作为唯一产品主线。**
2. **侧线 `E:\ResearchForge-V2-SideLine` 保持实验分支。**
3. 侧线 P2/P3 的代码和测试可作为移植来源，但不能作为主线替代品。
4. DSH 尚未通过 Adapter 级真实 ACP/模型验证，不得成为默认 Runtime。
5. 在侧线冻结并恢复测试绿之前，不启动新的 Runtime 生产接线。

> **最新漂移**：22:57 复核时侧线 `durable.py` 与 DSH Adapter 又在测试快照后发生变化，
> 未跟踪条目增至 129。漂移未改变“生产仍直接绑定 AgentRunner、DSH 仍为 headless”
> 的核心结论，但未重跑测试，故最新状态为 `NOT VERIFIED`。

## 2. 为什么不能直接继续 P3

侧线当前状态：

- P2：`57 passed / 7 failed`；失败来自 `FakeRunner.start()` 未同步新参数。
- P3 指定 54 项：`54 passed`。
- P3 扩展：`test_durable_cross_attempt.py` 有 1 项失败。
- RC5.1：`5 passed / 13 failed`；失败来自 `FakeAgentRunner.start()` 未同步
  `dag_id` / `agent_name`。
- 全量 unit：`392 passed / 26 failed / 1 skipped`（排除 PDF 收集失败）。
- 侧线仍在审计期间被修改，且检出缺少 2,504 个已跟踪路径。

因此“P3 指定测试绿”不等于“侧线可继续作为产品主线”。继续开发只会扩大移动目标和合并成本。

## 3. 推荐执行顺序

### 阶段 0：冻结与证据固定

1. 停止侧线并发编辑。
2. 生成不可变快照，记录：
   - Git status；
   - HEAD；
   - 关键文件 SHA-256；
   - 测试镜像路径；
   - 测试命令与原始结果。
3. 将 P2/P3 验收报告标记为“历史快照有效，当前侧线需重新验收”。

**门禁**：侧线在 30 分钟内无文件变化，且快照 hash 可复核。

### 阶段 1：测试契约对齐

只做测试/桩修复，不改生产代码：

- 为 `FakeRunner.start()` 增加 `resume_context` / `resume_existing`；
- 为 `FakeAgentRunner.start()` 增加 `dag_id` / `agent_name`；
- 确认 P2 64/64、RC5.1 18/18；
- 将 `test_durable_cross_attempt.py` 纳入 P3 正式套件，明确
  `pending -> unknown` 的期望语义。

**门禁**：侧线 P2、P3、RC5.1 和全量 unit 全部达到团队约定的绿色基线。

### 阶段 2：主线 Runtime 契约移植

先移植不含生产接线的最小层：

```text
runtime/harness/runtime_adapter.py
runtime/harness/runtime_factory.py
runtime/adapters/openhands/runtime_adapter.py
tests/unit/test_runtime_contract_shared.py
tests/unit/test_runtime_adapter.py
```

不要同时修改 `server.py` 的默认执行路径。

**门禁**：主线新增契约测试通过，既有 RC5.1 与全量回归不退化。

### 阶段 3：主线 v23 迁移

单独设计并测试迁移：

- 保留主线 `MIGRATIONS[22] = backup_runs`；
- 新增主线 `MIGRATIONS[23]`；
- 只增加 P3 表、task 列、event hash 列与索引；
- 保留 `backup_runs`；
- 增加主 v22 → v23、v23 → v22、v22 → v23 → v22 → v23 测试；
- 验证 project/task/event/Evidence Graph 数据完整性；
- 验证 `ReleaseService` 的 backup/restore 仍可用；
- 禁止覆盖主线 `store.py`。

**门禁**：临时真实库探针全部通过，`integrity_check = ok`，旧数据行数不变。

### 阶段 4：DurableTaskEngine 移植

移植：

```text
runtime/harness/durable.py
tests/unit/test_durable_*.py
tests/integration/test_durable_migration.py
tests/integration/test_durable_runtime_integration.py
```

必须把 `test_durable_cross_attempt.py` 纳入正式验收，不得只报 54 项。

**门禁**：P3 全量（含扩展）通过；无生产接线时既有系统行为不变。

### 阶段 5：生产接线（Feature Flag）

将：

```text
Sidecar -> AgentRunner -> OpenHands
```

改为：

```text
Sidecar -> AgentRuntime -> OpenHands
                        -> DSH (disabled by default)
```

同时让 `DagScheduler` 只依赖 `AgentRuntime`。

要求：

- 默认仍是 OpenHands；
- DSH 需要显式配置和 feature flag；
- 失败时回退路径有审计记录；
- `DurableTaskEngine` 成为唯一任务生命周期权威；
- 不允许双写 `tasks.state` 与 `durable_state` 造成状态分裂。

## 4. DSH 下一阶段

DSH 工作必须独立于主线产品迁移：

1. 实现真正的 ACP client：
   - `initialize`
   - `session/new`
   - `session/resume`
   - `session/prompt`
   - `session/cancel`
   - `session/close`
2. 统一 ACP 事件到 `RuntimeEvent` 的映射；
3. 做真实 stdio 握手与断开测试；
4. 做一次真实模型回合，记录 provider、模型、token、时间戳；
5. 保留 headless 作为 fallback，不把 headless 事件冒充 ACP；
6. 明确 DSH 版本、Node 版本、profile、补丁和部署路径。

**DSH 真实 ACP 和真实模型调用在当前 Adapter 上均为 `NOT VERIFIED`。**

## 5. 数据库迁移决策

| 决策 | 结论 |
| --- | --- |
| 复用侧线 v22 作为主线 v22 | `REJECT`：语义撞号 |
| 把侧线 v23 整文件合并 | `REJECT`：缺少主线 ReleaseService |
| 主线新增 v23 收敛迁移 | `ACCEPT`：保留主 v22 和 release 能力 |
| 侧线 v23 数据库直接给主 v22 打开 | `REJECT`：版本检查拒绝 |
| 侧线 v23 作为设计参考 | `ACCEPT` |

## 6. 验收门禁

下一阶段只有同时满足以下条件才允许进入生产合并：

| 门禁 | 要求 |
| --- | --- |
| Git 保护 | 分支/HEAD/RC1 基线不变；无未授权 commit |
| 侧线冻结 | 关键文件 hash 稳定 |
| P2 | 64/64 |
| P3 指定 | 54/54 |
| P3 扩展 | 全绿 |
| RC5.1 | 18/18 |
| 全量 unit | 无新增失败；环境缺失单独标注 |
| 迁移 | 主 v22 ↔ v23 双向测试、重复迁移、回滚、数据保留 |
| Release | backup/restore 回归通过 |
| Runtime | 生产契约接线有独立测试 |
| DSH | ACP 与真实模型分别有证据；未验证项继续标 `NOT VERIFIED` |

## 7. 十问结论

1. 侧线 P2 的主线已有能力：OpenHands 执行、DAG、任务/运行/事件、成本防护、领域服务。
2. 仅侧线存在：Runtime 契约/工厂、OpenHands 包装器、DSH headless Adapter、DurableTaskEngine、P2/P3 测试。
3. 侧线独立执行：`PARTIAL`；完整镜像可跑测试，检出不完整且当前未绿。
4. DSH Adapter 真实 ACP：`NO / NOT VERIFIED`。
5. 统一任务生命周期：`PARTIAL`；契约层有，生产未接线。
6. AgentRunner 直接绑定 Runtime：`YES`。
7. P3 直接继续侧线：仅实验分支可以；产品主线不可以。
8. 安全迁移：冻结 → 测试对齐 → 契约移植 → 主线 v23 → durable → 接线 → DSH ACP。
9. 单独处理迁移：主线 v22 `backup_runs` 与侧线 v22 durable 撞号；主线必须新增 v23。
10. 最安全下一步：不合并，先冻结侧线并修复测试契约，再开受控主线移植。

## 8. 最终结论

| 维度 | 判定 |
| --- | --- |
| 本次只读审计执行 | `PASS` |
| 历史 v22 P2 离线契约 | `PASS` |
| 历史 v22 P3 离线引擎 | `PASS` |
| 当前侧线 P2 | `FAIL` |
| 当前侧线 P3 指定套件 | `PASS` |
| 当前侧线 P3 扩展套件 | `FAIL` |
| 当前侧线全量回归 | `FAIL` |
| DSH ACP 经 Adapter | `NOT VERIFIED` |
| 侧线完整产品独立执行 | `PARTIAL` |
| 当前整树合并安全 | `FAIL` |
| 下一阶段就绪 | `BLOCKED`（直到快照冻结和测试恢复） |

**建议：暂停生产合并，保留侧线为实验分支；先完成冻结、测试对齐和主线 v23 独立迁移。**

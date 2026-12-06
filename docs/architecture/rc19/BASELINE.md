# RC19 Baseline — 多 Agent 协同

## 工作区基线

| 项目 | 值 |
| --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| 迁移前 Schema | v30（RC18 质量门禁） |
| 迁移后 Schema | v31（RC19 协作运行与任务） |

## 已有能力

- `runtime/harness/agent_registry.py`：10 个专业 Agent 定义（规划、文献、方法、写作、引用、审稿、数据等）。
- `runtime/harness/dag_scheduler.py`：DAG 调度、并行执行、失败传播与恢复（RC5/RC11）。
- `runtime/thesis/review_engine.py`：RC6.5 五角色学术交叉审稿，findings 绑定真实 graph 实体，冲突留人工裁决。

## RC19 缺口

1. 审稿角色没有注册为可调度的 Agent。
2. 审稿执行没有任务级状态、重试、耗时与成本记录。
3. 单个 reviewer 失败只产生一条 finding，无法在运行层审计。
4. 没有协作运行（collaboration run）的持久化历史。

## 保护约束

- 只做增量迁移；v11–v30 表与数据不动。
- 不修改 RC6.5 的 `review()` 行为；只新增公开方法。
- 不创建 commit。


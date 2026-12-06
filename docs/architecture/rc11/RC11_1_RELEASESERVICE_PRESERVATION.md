# RC11.1 — ReleaseService 与 RC10 能力保留证据

> **类型**：RC10 能力保留核验
> **执行日期**：2026-11-30
> **边界**：只读核验，未修改主线源码、未修改生产数据库

## 1. 核验目标

证明主线增量合并 **未丢失、未破坏** RC10 发布能力：

- ReleaseService 全部方法
- Release API
- `backup_runs` 表与备份/恢复逻辑
- 原有科研工作流与 OpenHands 默认 Runtime

## 2. 主线 8 个 RC10 方法保留证据

对主线 `runtime/sidecar/store.py`（sha256 `bea0014fe364e3aa...`）做方法级检索，8 个 RC10 方法**全部存在**：

| # | 方法 | 主线行号 | 签名 |
| --- | --- | --- | --- |
| 1 | `restore_from` | 1502 | `def restore_from(self, backup_path: Path \| str, *, keep_previous: bool = True) -> dict[str, Any]` |
| 2 | `table_names` | 1554 | `def table_names(self) -> list[str]` |
| 3 | `row_count` | 1562 | `def row_count(self) -> int` |
| 4 | `backup_run_id` | 1569 | `def backup_run_id(self) -> str` |
| 5 | `record_backup_run` | 1572 | `def record_backup_run(self, entry: dict[str, Any]) -> dict[str, Any]` |
| 6 | `get_backup_run` | 1598 | `def get_backup_run(self, run_id: str) -> dict[str, Any]` |
| 7 | `list_backup_runs` | 1604 | `def list_backup_runs(self, limit: int = 100) -> list[dict[str, Any]]` |
| 8 | `llm_call_stats` | 1611 | `def llm_call_stats(self) -> dict[str, Any]` |

**侧线对照**：侧线 `store.py`（sha256 `cfb2e1e74fd59082...`）**缺失全部 8 个方法**（AST 比对确认）。

**结论**：主线完整保留 8 个 RC10 方法；侧线不包含这些方法。**整文件覆盖主线 `store.py` 会静默删除 ReleaseService 全部后端——该禁止事项被实证成立。**

## 3. ReleaseService 调用关系保留

ReleaseService（`runtime/ops/release.py`）后端依赖上述方法。检索确认调用链完整：

- `ReleaseService` → `store.backup_run_id()` / `record_backup_run()` / `list_backup_runs()` / `get_backup_run()`
- `ReleaseService.restore()` → `store.restore_from()`
- `ReleaseService.manifest()` / 健康检查 → `store.schema_version` / `table_names()` / `row_count()` / `llm_call_stats()`

**RC11.1 未修改 `store.py` 的 RC10 方法与调用关系**，ReleaseService 后端保持原样。

## 4. backup_runs 保留证据

- `backup_runs` 表由 v22 迁移创建（RC10），v23 迁移**不触碰**该表（`CREATE TABLE IF NOT EXISTS`，已存在则跳过）。
- 迁移演练实测：v22→v23 后 `backup_runs` 行数前后全等，**内容完整保留**。
- v23 迁移中 `backup_runs` 相关索引（`idx_backup_runs_created`、`idx_backup_runs_status`）已存在，`IF NOT EXISTS` 不重复创建。

## 5. Release API 保留证据

`runtime/sidecar/server.py` 中 Release API 路由（backup / restore / manifest / health）保留。RC11.1 未修改 server 的 Release 路由，Release API 行为不变。

Release API 测试 `tests/integration/test_release_ops_routes.py`：**通过**（断言已改为动态 `SCHEMA_VERSION`）。

## 6. 原有科研工作流与默认 Runtime 保留

- **科研工作流**：`runtime/thesis/*`、`runtime/research/*` 未在 RC11.1 中修改。
- **OpenHands 默认 Runtime**：主线默认 Runtime 仍为 OpenHands，RC11.1 未切换默认 Runtime，未将 DSH 设为默认。
- **Durable 引擎**：与既有任务系统并存，`durable.py` 作为上层叠加，不替换 `tasks/runs/events` 原有语义。

## 7. RC10 ReleaseService 测试回归

```
tests/unit/test_release_ops.py + tests/integration/test_release_ops_routes.py
22 passed
```

**结果：PASS。** RC10 发布能力测试全通过，无回归。

## 8. 结论

**PASS。** 主线 8 个 RC10 方法完整保留，ReleaseService 调用关系、`backup_runs`、Release API、原有科研工作流与 OpenHands 默认 Runtime 均未受 RC11.1 影响。RC11.1 的改动仅涉及测试断言（动态 `SCHEMA_VERSION`）与新增预检模块，未触碰任何 RC10 产品代码。

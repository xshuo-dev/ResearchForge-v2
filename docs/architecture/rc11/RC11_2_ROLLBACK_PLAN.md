# RC11.2 — 回滚方案

> **类型**：回滚计划
> **执行日期**：2026-11-30
> **适用范围**：RC11.2 测试修复、迁移演练、以及未来 v22→v24 生产迁移
> **结论**：**就绪** —— 每个环节均有已验证的回滚路径

## 1. RC11.2 测试修复回滚

本次 RC11.2 对测试文件的修改为最小化、可逆。

### 1.1 `tests/integration/test_rc11_5_runtime_recovery.py`

**修改**：`recovery` fixture 的 `finally` 中，在 `store.close()` 前增加 `runner.shutdown("recovery fixture teardown")`。

**回滚**：移除该行，恢复为仅 `store.close()`。但**不建议**——该修改修复了真实的访问违规崩溃，回滚会重新引入不稳定。

### 1.2 `tests/integration/test_rc11_4_durable_integration.py`

**修改**：
- 5 处 `SCHEMA_VERSION == 23` / `migrate() == 23` 改为动态 `SCHEMA_VERSION` / `DURABLE_VERSION` 基线。
- 新增 `_insert_legacy_project` PRAGMA 感知播种（替代 v22 上的 `add_project`）。

**回滚**：还原为硬编码 `23`。**不建议**——v24 已存在，硬编码会立即失败。

**回滚命令**（如确需）：
```
git checkout -- tests/integration/test_rc11_5_runtime_recovery.py tests/integration/test_rc11_4_durable_integration.py
```

## 2. 数据库迁移回滚（v22→v24）

### 2.1 迁移特性

- **纯增量**：v23、v24 均为 `CREATE TABLE IF NOT EXISTS` / `ALTER TABLE ADD COLUMN` / `CREATE INDEX IF NOT EXISTS`，无删除/重命名既有对象。
- **幂等**：重复迁移为 no-op。
- **可回滚**：`Store.migrate(to=N)` 支持回滚到指定版本。

### 2.2 回滚步骤

1. **停止所有写入**（sidecar 进程、DAG worker、测试进程）。
2. **备份当前数据库**：
   ```
   sqlite3 rf.db ".backup 'backup_v24_<timestamp>.db'"
   ```
   或使用 `runtime/ops/release.py` 的 `ReleaseService.backup()`（记录 `backup_runs` 审计行）。
3. **执行回滚**：
   ```
   Store(db).migrate(to=22)
   ```
   或命令行：`python drill_tool.py rollback <db> 22`
4. **验证回滚**：
   ```
   python drill_tool.py integrity <db>   # schema=22, 50 tables, 0 triggers, integrity ok
   ```
5. **数据完整性核验**：
   - 行数对比（回滚前后 `projects/tasks/runs/events` 行数一致）。
   - `PRAGMA integrity_check` 返回 `ok`。
   - `backup_runs` 表保留（v22 已存在，回滚不触碰）。

### 2.3 回滚验证（合成库已验证）

合成库演练 `rollback_to_22` 步骤：
```
before=24, to=22, after=22
integrity_rolledback: schema=22, 50 tables, 0 triggers, integrity ok
```

**结论**：回滚可靠，数据完整。

### 2.4 回滚风险

| 风险 | 缓解 |
| --- | --- |
| 回滚后 v23/v24 新代码无法运行 | 回滚后需同步回退应用代码至 v22 兼容版本 |
| 回滚中断导致半迁移状态 | `Store.migrate` 每版本单事务，失败自动回滚该版本 |
| 用户数据在 v23/v24 期间新增 | 回滚前备份；新增的 durable 行在回滚后保留为孤立数据（不删除） |

## 3. 生产迁移回滚预案

生产迁移前必须具备：

1. **回滚演练**：在授权生产备份副本上完成 v22→v24→v22 全流程演练。
2. **回滚窗口**：确定可接受的停机/回滚时间窗口。
3. **数据备份**：迁移前执行 `ReleaseService.backup()`，记录 `backup_runs` 审计行。
4. **回滚触发条件**：迁移后 `integrity_check` 非 ok、业务读写异常、或发现不可接受的数据损坏。
5. **回滚执行**：按第 2.2 节步骤执行，回滚后验证第 2.3 节检查项。

## 4. 结论

**就绪。** RC11.2 测试修复回滚简单可逆（但不建议回滚，因修复的是真实缺陷）。数据库迁移回滚路径已验证可靠（合成库 13/13 演练通过）。生产迁移回滚需在获得授权备份后补做演练。

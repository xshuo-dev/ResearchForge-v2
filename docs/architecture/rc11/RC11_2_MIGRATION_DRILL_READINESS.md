# RC11.2 Stage D — 生产规模数据库演练准备

> **类型**：迁移演练工具与就绪度
> **执行日期**：2026-11-30
> **结论**：**PARTIAL** —— 工具链与合成库演练全部就绪（13/13）；**生产备份演练 BLOCKED**（无授权备份）

## 1. 约束

- **不访问、不修改、不迁移生产数据库。**
- 生产备份副本演练在获得用户授权的备份前，明确标记 **BLOCKED**。
- 全部可执行验证使用**合成数据库**与**隔离测试库**，位于 `E:\ResearchForge\.work\rc11\rc11_2\`。

## 2. 交付工具

新增可复用演练工具链（隔离目录，非产品代码）：

- `.work\rc11\rc11_2\drill_tool.py`：单步命令行工具。
  - `integrity <db>`：`PRAGMA integrity_check` + SHA256 + 对象清单。
  - `preflight <db>`：只读脏数据预检。
  - `snapshot <db> <out.json>`：对象/行数清单 + 文件 SHA256。
  - `migrate <db>`：执行 `Store.migrate()` 至当前版本。
  - `rollback <db> <to>`：回滚到指定版本。
  - `write <db>`：迁移后业务读写验证。
- `.work\rc11\rc11_2\drill_driver.py`：端到端演练驱动（见第 3 节）。

## 3. 合成库演练（13/13 PASS）

驱动链在隔离合成库上执行全部可验证步骤：

| 步骤 | 结果 |
| --- | --- |
| build_v22_baseline | PASS（播种 5 projects / 5 tasks / 5 runs / events） |
| integrity_pre | PASS（schema=22，50 表，0 触发器，integrity ok） |
| preflight_pre | PASS（0 findings，干净） |
| snapshot_pre | PASS（对象/行数/SHA256 快照） |
| migrate_to_latest | PASS（v22 → v24） |
| integrity_post | PASS（schema=24，58 表，6 触发器，integrity ok） |
| preflight_post | PASS（0 findings） |
| write_read_after | PASS（`backup_runs` 存在，durable 表存在，写读往返 ok） |
| repeat_migrate | PASS（重复迁移幂等） |
| rollback_to_22 | PASS（24 → 22） |
| integrity_rolledback | PASS（schema=22，50 表，0 触发器，integrity ok） |
| reapply_latest | PASS（22 → 24 再迁移） |
| write_read_final | PASS（业务读写正常） |

**对象变化**：v22（50 表/0 触发器）→ v24（58 表/6 触发器），`integrity_check` 前后均 `ok`，`backup_runs` 与 durable 表保留，写读往返正常，回滚与再迁移可靠。

证据：`.work\rc11\rc11_2\drill\drill_report.json`。

## 4. 各能力就绪度

| 能力 | 状态 |
| --- | --- |
| 备份副本校验工具 | **就绪**（`drill_tool.py integrity` + SHA256） |
| SHA256 校验 | **就绪**（snapshot / integrity 均输出文件 SHA256） |
| Schema 清单生成 | **就绪**（snapshot 输出表/索引/触发器清单） |
| 行数与数据完整性检查 | **就绪**（snapshot 行数 + integrity_check） |
| 迁移前 Preflight | **就绪**（`runtime/ops/preflight.py` + `drill_tool preflight`） |
| 增量迁移执行 | **就绪**（`drill_tool migrate`，纯增量幂等） |
| 重复迁移验证 | **就绪**（driver repeat_migrate PASS） |
| 回滚验证 | **就绪**（driver rollback_to_22 + integrity PASS） |
| 恢复验证 | **就绪**（reapply_latest 后写读 PASS） |
| 迁移后业务读写验证 | **就绪**（driver write_read_after/final PASS） |
| 演练报告自动生成 | **就绪**（`drill_report.json` 自动产出） |
| **真实生产备份演练** | **BLOCKED**（无用户授权的生产备份副本） |

## 5. 生产演练 BLOCKED 说明

磁盘上所有疑似库文件均非授权生产备份（详见 RC11.1 候选扫描：`_rf_live_state`、`evidence/test-appdata-backup-*`、`.tools/*` 等均为本地开发/测试态，schema 5/6/22）。**无用户明确提供或授权的生产备份副本存在**，按任务要求不得以合成库冒充生产演练，标记 **BLOCKED**。

**解除条件**：用户提供授权的生产数据库备份副本后，可直接用本工具链执行：
`integrity → preflight → snapshot → migrate → integrity → write → (回滚验证 on 独立副本)`。

## 6. 结论

**PARTIAL。** 迁移演练工具链与合成库全链路（13/13）已就绪，覆盖校验、预检、快照、迁移、重复迁移、回滚、恢复、业务读写与报告。**生产备份演练因缺少授权备份保持 BLOCKED**，工具已就绪待用。

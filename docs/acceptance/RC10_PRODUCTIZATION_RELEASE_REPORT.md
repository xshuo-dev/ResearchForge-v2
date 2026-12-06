# RC10 — Productization & Release 验收报告

- **阶段**：RC10（产品化与发布）
- **完成日期**：2026-11-27（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（仍为祖先，未被改写）
- **分支**：`fix/thesis-workspace-delivery-rc1`（未切换）
- **结论**：**PASS（确定性运维/发布基础设施）**；完整生产化交付（真实部署/安装/升级）见 §9 边界

## 1. 执行前保护核验

```
git branch --show-current   # fix/thesis-workspace-delivery-rc1
git rev-parse HEAD          # ca595a5e34167f423c8aa1b764c03aa54b8dae1a
git log --oneline -3
```

- HEAD 自 RC9 验收后前进至 `ca595a5`，为**另一上传窗口**新增的两个纯文档 commit（`docs/github/*`、
  `README.md`、`.env.example`、`.gitignore`）。RC1 基线 `02cb69c` 经 `git merge-base --is-ancestor`
  确认仍是 HEAD 的祖先，**基线未被改写**。
- 未执行 `git reset` / `git clean` / `git rebase`；未创建任何 commit/push。
- RC1–RC9 全部实现、验收报告、v11–v21 迁移全部保留。
- RC5.1 的 13 项既有测试失败保持范围外，未修、未伪装通过。

## 2. 修改文件清单

### 2.1 新增
| 文件 | 说明 |
|---|---|
| `runtime/ops/__init__.py` | RC10 运维/发布包，导出 `ReleaseService` |
| `runtime/ops/release.py` | `ReleaseService`：发布清单、健康、指标、发布前检查、已校验的 SQLite 备份/恢复 |
| `tests/unit/test_release_ops.py` | 单元测试（14） |
| `tests/integration/test_release_ops_routes.py` | `/v1/release*` 路由集成测试（8） |
| `docs/acceptance/RC10_PRODUCTIZATION_RELEASE_REPORT.md` | 本验收报告 |

### 2.2 修改（纯增量）
| 文件 | 改动 |
|---|---|
| `runtime/sidecar/store.py` | **v22 迁移**（`SCHEMA_VERSION = 22`，新增 `backup_runs` 表 + 索引）；新增 `table_names()`/`row_count()`/`backup_run_id()`/`record_backup_run()`/`get_backup_run()`/`list_backup_runs()`/`llm_call_stats()`/`restore_from()` |
| `runtime/sidecar/server.py` | 导入并构造 `ReleaseService`（备份目录为 `<store.dir>/backups`）；新增 `/v1/release/*` 路由（manifest/health/metrics/preflight/backups/backup/restore） |

**未改动**：RC6–RC9 领域模块逻辑零改动；仅做纯增量迁移与新增运维层，未重造既有能力。

## 3. 审计结论（避免重复建设）

审计确认以下能力**已存在并复用**，RC10 不重复实现：
- 模型配置（`/v1/provider`、`settings` 表）、Agent 注册表、MCP、任务事件流、审批门、预算防护。
- 密钥安全：`runtime/security/secrets.py`（`SecretStore`，DPAPI 保护、`redact`/`redact_mapping`）。
- 基础备份/完整性：`Store.backup()`、`Store.integrity()`、审计日志、`llm_call_log`。
- 发布文档：`docs/delivery/*`、`docs/github/*`（由上传窗口维护）。

**发现的关键缺口**：`deploy/scripts/*.sh` 与 `runtime/cloud/backup.py` 均为 **PostgreSQL** 运维面，
而 ResearchForge 本地持久化是 **SQLite**。缺少面向本地 SQLite 的、**真实可验证**的备份/恢复编排、
发布清单、运行指标与发布前检查。RC10 即补齐这一运维/发布增量。

## 4. 数据库 Schema 迁移（v21 → v22）

**v22（RC10 产品化/发布）——纯增量，单表**
- 新表 `backup_runs`：每次备份运行的真实记录——`database_path`、`file_path`、`byte_size`、
  `table_count`、`row_count`、`integrity`、`sha256`、`schema_version`、`status`、`note`。
- 索引：`idx_backup_runs_created`、`idx_backup_runs_status`。
- 不删列、不改既有表、不重写旧行；`projects`/`backup_runs` 等既有 v1–v21 语义完整保留。

**迁移安全性质（真实库验证）**
```
SCHEMA_VERSION 22 -> actual 22
idempotent -> 22
backup_runs table: True
rollback to v21 -> 21 backup_runs present: False
re-migrate to v22 -> 22
row preserved: Demo
integrity: ['ok']
```
逐版本事务、失败整体回滚、重复启动幂等、回滚可逆、旧数据不丢（与 v19–v21 一致）。

## 5. 功能与接口

### 5.1 `ReleaseService`（`runtime/ops/release.py`）
- `manifest()`：产品/版本/schema/表数/特性清单（特性来自确定性记录，结构证明由 preflight 的表检查承担）。
- `health()`：真实 `PRAGMA integrity_check` 判定 + schema + 最近一次备份。
- `metrics()`：真实表数/行数/项目数/备份运行数/模型调用聚合（`llm_call_stats`）。
- `preflight()`：发布前检查——完整性、必需表存在、schema 版本、是否已有已校验备份。任一 `fail` → `blocked`。
- `backup()`：`Store.backup()` 一致复制 → 计算 sha256 → 以只读连接校验副本完整性与表/行数 → 记录 `backup_runs` → 审计。
- `restore(run_id)`：仅从已校验备份运行恢复；恢复前**独立重新校验**目标文件；原子替换并保留旧库，恢复后重跑迁移。

### 5.2 HTTP 路由（`runtime/sidecar/server.py`）
`GET /v1/release/manifest`、`GET /v1/release/health`、`GET /v1/release/metrics`、
`GET /v1/release/preflight`、`GET /v1/release/backups`、`POST /v1/release/backup`、
`POST /v1/release/{run_id}/restore`。

## 6. 关键规则（不伪造）

- **备份是真实文件操作**：备份落盘后以只读连接重新计算 sha256 与完整性，副本不合格即拒绝记录为 `ok`。
- **备份计数描述产物**：`table_count`/`row_count` 统计的是**备份文件内**实际内容，而非当前库。
- **恢复前独立复核**：恢复不信任历史记录，重新对目标文件做完整性校验；文件缺失/损坏/非 SQLite → `ReleaseError`。
- **恢复可逆**：默认保留 `<db>.pre-restore-<stamp>`，坏恢复可回退。
- **指标来自真实记录**：`metrics` 无记录时如实为 0，不虚报；`preflight` 无备份时记 `warn`（非 `fail`）。
- **无模型调用**：RC10 为确定性运维层，不涉及模型，不存在模型验证结果。

## 7. 数据兼容与真实证据

### 7.1 全链路备份/恢复真实库证据（`.work/_rc10_db_evidence.py` → `.work/_rc10_db_evidence.log`）
```
manifest version 0.2.0 schema 22
health True ['ok']
metrics before 23 llm 0
backup bk_ec3c368784b6 bytes 618496 tables 50 rows 23 sha 30d899a84b09
metrics after mutation rows 27 llm 1
restore bk_ec3c368784b6 prev kept True schema 22
metrics after restore rows 24 llm 0
preflight [('integrity','pass'),('schema_tables','pass'),('schema_version','pass'),('backup','warn')]
```
备份后对库做了两项变更（新增任务、1 次模型调用），恢复后两者均回退，库可用、完整性 `ok`。

## 8. 测试

**测试命令（PowerShell，真实数据库、离线确定性）：**
```
.venv\Scripts\python.exe -m pytest <paths> -q -p no:cacheprovider -p no:tmpdir
```

### 8.1 RC10 专项（全部通过）
```
tests/unit/test_release_ops.py                     14 passed
tests/integration/test_release_ops_routes.py       8 passed
----------------------------------------------------------------------
RC10 合计：22 passed
```
覆盖：清单、健康、指标（含 llm 聚合）、preflight（含无备份 warn）、真实备份文件+记录、备份历史追加、
恢复回退、恢复保留旧库、恢复拒绝未知运行/缺失文件/损坏文件，以及全部路由。

### 8.2 回归（RC1–RC9 + RC10）
```
328 passed, 4 deselected in 42.65s    # 4 条 realnetwork 外部 API 测试单列
```
覆盖 RC6.1–RC8、RC9（86）、RC1 对话、RC10（22）全量，无回归。

### 8.3 离线 / 真实模型 / 真实 API 分离
- **离线确定性测试**：RC10 全部（22）——真实 SQLite、真实文件复制，无模型、无外部依赖。**PASS。**
- **真实模型测试**：RC10 不涉及模型，**N/A**。
- **真实外部 API 测试**：RC10 不直接调用外部 API；RC6.2 的 `realnetwork` 为既有能力回归，单独标注。

## 9. 验收矩阵

| 验收项 | 结果 | 证据 |
|---|---|---|
| 发布清单可读且指向真实 schema | **PASS** | §5.1、§8.1 |
| 健康检查基于真实完整性 | **PASS** | §7.1 |
| 运行指标来自真实记录、不虚报 | **PASS** | §7.1、§8.1 |
| 发布前检查逐项评估真实状态 | **PASS** | §8.1 |
| 备份是真实文件 + sha256 + 完整性校验 | **PASS** | §7.1 |
| 恢复真实回退、可逆、可复核 | **PASS** | §7.1、§8.1 |
| 备份运行历史追加、可查 | **PASS** | §8.1 |
| v22 迁移成功、幂等、可回滚、不丢数据 | **PASS** | §4 |
| RC1–RC9 无回归 | **PASS** | 328 passed |
| RC10 单元 + 集成测试全过 | **PASS** | 22 passed |
| 未修改 RC1–RC9 既有验收成果 | **PASS** | §1 |
| 未伪造备份/版本/指标/验证结果 | **PASS** | §6 |

**结论：RC10 —— PASS（产品化与发布运维基础）。**

## 10. 边界与未解决问题

1. **生产化交付范围**：RC10 交付的是**确定性的运维与发布基础**（清单、健康、指标、preflight、已校验备份/恢复）。完整产品化的**真实部署/安装/升级验证**（打包分发、systemd 服务、真实升级路径）中，SQLite 备份/恢复与运维检查已在代码层真实实现并通过测试；但**未在本环境对打包产物执行真实安装/升级演练**，该部分如实记为 **PARTIAL**，不得据此宣称生产环境已可用。
2. **既有 PostgreSQL 运维面**：`deploy/scripts/*.sh`、`runtime/cloud/backup.py` 面向云控制面 PostgreSQL，与本地 SQLite 并存但互不相同；本阶段未改动，避免混淆。
3. **真实模型路径（环境 BLOCKED，跨阶段）**：RC6.4/RC6.5/RC7 的真实模型分析因凭据/端点不匹配受限；RC10 不依赖模型，此限制不阻塞 RC10。
4. **项目级权限深度**：沿用 RC9 的本地单用户 + 归属边界模型，多用户 RBAC 仍需项目负责人决策。
5. **RC5.1 13 项既有测试失败**：明确范围外，未修，不伪装通过。

## 11. 阶段交付状态

RC10 为产品化与发布主阶段。本阶段确定性运维/发布基础已通过验收（**PASS**）；
**生产环境真实安装/升级演练**记 **PARTIAL**（本环境未执行）。

**按任务要求，本阶段完成后停止，不自动进入下一阶段。**

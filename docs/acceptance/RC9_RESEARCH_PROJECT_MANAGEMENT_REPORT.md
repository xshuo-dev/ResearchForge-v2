# RC9 — Research Project Management 验收报告

- **阶段**：RC9（科研项目管理）——当前唯一产品主开发阶段
- **完成日期**：2026-11-26（Asia/Shanghai）
- **基线**：RC1 `02cb69cf72c7ed69d59df72f1d5edf448c1c3457`（**未变**）
- **分支**：`fix/thesis-workspace-delivery-rc1`（未切换）
- **范围依据**：`docs/roadmap/RC9_RESEARCH_PROJECT_MANAGEMENT_PLAN.md`
- **结论**：**PASS**（确定性、离线、真实数据库；真实模型路径不涉及，如实标注）

## 1. 执行前保护核验

开始前执行并记录：

```
git status --short        # 22 modified(tracked) / 127 untracked，均为既有工作区改动
git branch --show-current  # fix/thesis-workspace-delivery-rc1
git rev-parse HEAD         # 02cb69cf72c7ed69d59df72f1d5edf448c1c3457
```

- 未执行 `git reset` / `git clean` / `git rebase`；未创建任何 commit/push。
- RC1–RC8 既有实现、验收报告、RC6.1–RC8 数据库迁移（v11–v18）全部保留。
- GitHub 上传窗口维护的安全审计/上传准备文档与相关未跟踪文件未触碰。
- RC5.1 的 13 项既有测试失败保持范围外，未修、未伪装通过。

## 2. 修改文件清单

### 2.1 新增
| 文件 | 说明 |
|---|---|
| `runtime/thesis/project_manager.py` | RC9 核心：`ResearchProjectService`（项目生命周期、计划/里程碑、文献收藏与知识库、研究日志、进度聚合、导入导出、快照/恢复、版本视图） |
| `tests/unit/test_project_manager.py` | 单元测试（44） |
| `tests/integration/test_project_management_integration.py` | 集成测试：建项目→计划→里程碑→收藏→进度→导出/导入→快照全链路（16） |
| `tests/integration/test_project_management_routes.py` | HTTP 路由集成测试（19） |
| `tests/integration/test_project_isolation_integration.py` | 项目级隔离边界集成测试（7） |
| `docs/acceptance/RC9_RESEARCH_PROJECT_MANAGEMENT_REPORT.md` | 本验收报告 |

### 2.2 修改（纯增量）
| 文件 | 改动 |
|---|---|
| `runtime/sidecar/store.py` | **v19/v20/v21 迁移**（见 §3）；新增 `projects` 生命周期列与 `project_phases`/`project_milestones`/`project_collection_items`/`project_logs`/`project_snapshots` 表及索引；新增对应 store 方法（`add_phase`/`get_phase`/`list_phases`/`set_phase_status`、`add_milestone`/`list_milestones`/`set_milestone_status`、`add_collection_item`/`list_collection`/`remove_collection_item`、`add_log_entry`/`list_logs`、`list_snapshots`、`project_exists`、`update_project`/`set_project_status` 等） |
| `runtime/sidecar/server.py` | 构造 `self.graph = EvidenceGraphService(store)` 与 `self.projects_service = ResearchProjectService(store, graph=self.graph)`；新增 `/v1/projects*` 下 RC9 管理路由（见 §4） |

**未改动**：RC6/RC7/RC8 领域模块（证据图、文献核验、PDF、论点验证、审稿、质量评价、工作流、修订）的逻辑零改动——RC9 只做组织、聚合、隔离与持久化，不重造领域能力。

## 3. 数据库 Schema 迁移（v18 → v21）

`SCHEMA_VERSION = 21`。迁移在打开 Store 时自动执行，逐版本独立事务，失败整体回滚，重复启动幂等。

### 3.1 迁移前（v18）
- 含 RC1–RC8 全部表（`projects`、`tasks`、`evidence_*`、`review_*`、`quality_*`、`claim_verifications`、`workflow_*`、`revision_*` 等）。
- `projects` 仅有：`project_id, name, root, archived, created_at, updated_at`。

### 3.2 迁移后（v21，纯增量）

**v19（RC9.1 + RC9.2）——项目生命周期与研究计划/里程碑**
- `projects` 增加列（`ALTER TABLE ADD COLUMN`，旧行安全默认，**不重写旧行**）：
  `topic`, `description`, `discipline`, `status`(默认 `active`), `completed_at`。
- 新表 `project_phases`（项目阶段：`order_index`、`status`）。
- 新表 `project_milestones`（里程碑：`workflow_stage` 对齐真实 RC7 阶段、`depends_on`、`status`、`achieved_at`）。
- 索引：`idx_project_phases_project`、`idx_project_milestones_project`。

**v20（RC9.3 + RC9.4）——文献收藏与研究日志**
- 新表 `project_logs`（真实研究日志：`event`/`message`/`detail`/`created_at`）。
- 新表 `project_collection_items`（文献收藏：`doi_normalized`/`title_normalized` 用于去重、`source_id` 关联证据图、`verification_state`、`tags`）。
- 唯一索引按 DOI 去重（有 DOI 时），无 DOI 时按归一化标题去重。

**v21（RC9.5）——项目快照**
- 新表 `project_snapshots`（`payload` 序列化 + `content_sha256`，恢复前校验哈希）。

### 3.3 迁移安全性质（真实库验证）
- **纯增量**：全部为 `ADD COLUMN` / `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`；不删列、不改既有语义、不重写旧行。
- **事务**：每个版本一个事务（显式 `BEGIN`），部分失败整体回滚，不留半成品表。
- **回滚**：每个版本提供 `down`（v19/v20/v21 均验证可回滚到 v18）。
- **幂等**：重复 `migrate()` 返回 21，不重复建表。
- **旧数据保留**：v18→v21 回滚再前进后，`projects` 既有行完整保留（见 §6 迁移探针证据）。

## 4. 功能与接口

### 4.1 `ResearchProjectService`（`runtime/thesis/project_manager.py`）
项目：`create_project`、`get_project`、`list_projects`、`update_project`、`set_project_status`、`archive_project`。
计划/里程碑：`add_phase`/`list_phases`/`get_phase`/`set_phase_status`、`add_milestone`/`list_milestones`/`get_milestone`/`set_milestone_status`、`get_research_plan`。
收藏/知识库：`add_to_collection`/`collect_source`/`list_collection`/`get_collection_item`/`set_collection_tags`/`remove_from_collection`、`get_knowledge_base`（关联真实证据图 Source）。
日志/进度：`add_log_entry`/`list_logs`、`get_progress`（聚合真实 workflow/review/quality/revision 状态）。
版本/恢复/导入导出：`list_versions`（指向 RC8 `revision_versions`）、`create_snapshot`/`list_snapshots`/`restore_snapshot`、`export_project`/`import_project`。

### 4.2 HTTP 路由（`runtime/sidecar/server.py`）
`POST /v1/projects/{id}/status`、`PATCH /v1/projects/{id}`、`GET /v1/projects/{id}/plan`、
`GET /v1/projects/{id}/phases`、`GET /v1/projects/{id}/milestones`、
`GET /v1/projects/{id}/knowledge-base`、`POST /v1/projects/{id}/collect`、
`DELETE /v1/projects/{id}/collect/{item}`、`PUT /v1/projects/{id}/collect/{item}/tags`、
`GET /v1/projects/{id}/progress`、`GET /v1/projects/{id}/logs`、`POST /v1/projects/{id}/log`、
`GET /v1/projects/{id}/export`、`POST /v1/projects/import`、`POST /v1/projects/{id}/import`、
`POST /v1/projects/{id}/snapshot`、`GET /v1/projects/{id}/snapshots`、
`POST /v1/projects/{id}/snapshot/{snap}/restore`、`GET /v1/projects/{id}/versions`、
`POST /v1/projects/{id}/archive`。

## 5. 关键规则（不伪造）

- **项目状态机**：`active/paused/completed/archived` 受合法跳转映射约束，非法跳转拒绝；`archived` 拒绝一切写操作但可重开；`completed` 只能归档，不静默重开。
- **进度如实**：`get_progress` 从真实记录聚合；某工作流阶段失败即标 `failed`；无记录时如实为空/未开始，不虚报。
- **收藏去重**：归一化 DOI（小写、剥离 `doi.org/`/`doi:`）优先，无 DOI 用归一化标题；重复收藏返回既有项，不重复建。
- **验证状态不伪造**：收藏项的 `verification_state` 如实镜像证据图 Source 的核验结果，绝不自行升级为 `verified`。
- **快照/导入校验**：导出载荷哈希仅覆盖规范键（`format/project/phases/milestones/collection/logs`）；恢复前校验哈希；导入到已有项目需 `overwrite`。

## 6. 数据兼容性与迁移真实证据

### 6.1 迁移探针（真实 SQLite 库，`runtime.sidecar.store.Store`）
```
SCHEMA_VERSION 21 -> actual 21
idempotent re-migrate -> 21
created prj_7b29cd69d9c8 status= active
v21 proj tables: ['project_collection_items', 'project_logs', 'project_milestones',
                  'project_phases', 'project_snapshots', 'projects']
rollback to v18 -> 18 v19+ tables: ['projects']
re-migrate to v21 -> 21 row preserved: <sqlite3.Row ...>   # 旧行在回滚+前进后保留
integrity: ['ok']
```

### 6.2 全链路真实库证据（`.work/_rc9_db_evidence.py` → `.work/_rc9_db_evidence.log`）
```
SCHEMA_VERSION = 21 ; store.schema_version = 21
legacy row status=active topic='' archived=0
created project ... name=Catalyst reaction study status=active
plan phases=['Literature', 'Analysis']
  Literature status=completed milestone=Reviewed literature status=achieved
completed project status=completed completed_at=...
archived project status=archived archived_flag=1
archived project write refused: project ... is archived and cannot be modified
cross-project phase access refused: unknown phase ...
knowledge base items=2 bound=2 verified=1 dedup_returns_existing=True
progress milestones={'total': 1, 'achieved': 1} logs=1
  workflow stages={'plan': 'completed', 'review': 'failed'}
export format=rf.project.v1 hash=...
imported project=... phases=1 milestones=1 collection=1
snapshot=... for=checkpoint phases_after_restore=1
```
（两次运行哈希不同仅因运行时间戳，字段结构一致，非缺陷。）

## 7. 测试

**测试命令（PowerShell，真实数据库、离线确定性）：**
```
.venv\Scripts\python.exe -m pytest <paths> -q -p no:cacheprovider -p no:tmpdir
```

### 7.1 RC9 专项（全部通过）
```
tests/unit/test_project_manager.py                       44 passed
tests/integration/test_project_management_integration.py 16 passed
tests/integration/test_project_management_routes.py      19 passed
tests/integration/test_project_isolation_integration.py   7 passed
----------------------------------------------------------------------
RC9 合计：86 passed
```

### 7.2 回归（RC6–RC8 + RC1 对话 + RC9）
```
306 passed, 4 deselected in 35.95s     # 4 条 realnetwork 外部 API 测试被 deselect
```
- 覆盖 RC6.1 证据图、RC6.2 文献核验、RC6.3 PDF、RC6.4 论点验证、RC6.5 审稿、RC6.6 质量评价、
  RC7 工作流、RC8 修订、RC1 对话工作区，以及 RC9 全部套件。
- 唯一一次未带 `-m "not realnetwork"` 的全量跑出现 1 条失败：
  `tests/integration/test_literature_verification_integration.py::test_real_api_wrong_doi_not_found`
  （`@pytest.mark.realnetwork`，live Crossref）。重跑通过、直连 Crossref 探针返回 `HTTP 404`，
  判定为**外部 API 偶发抖动**，非 RC9 回归、非缺陷（与 RC6.2 已记录的「真实 API 偶发抖动需重跑」一致）。

### 7.3 离线 / 真实模型 / 真实 API 分离
- **离线确定性测试**：RC9 全部（86）——真实 SQLite，无模型、无外部依赖。**PASS。**
- **真实模型测试**：RC9 不涉及模型调用，无此路径，**不适用（N/A）**。
- **真实外部 API 测试**：RC9 不直接调用外部 API；RC6.2 的 `realnetwork` 测试为既有能力回归，
  单独标注，偶发抖动如实记录，不伪报。

## 8. 验收矩阵

| 验收项 | 结果 | 证据 |
|---|---|---|
| Schema 迁移 v18→v21 成功 | **PASS** | §3、§6.1 |
| 原有数据库数据完整保留 | **PASS** | §6.1 回滚前进后旧行保留、integrity ok |
| Evidence Graph 实体/关系真实持久化 | **PASS** | RC9 经 graph 关联 Source；§6.2 |
| 项目可真实创建/编辑/状态/归档 | **PASS** | §6.2、86 测试 |
| 计划/里程碑真实持久化且归属清晰 | **PASS** | §6.2 |
| 收藏去重真实生效、不冒充已核验 | **PASS** | §6.2 `dedup_returns_existing=True` |
| 项目进度来自真实记录、不伪造 | **PASS** | §6.2 失败阶段如实标 failed |
| 跨项目访问被拒绝（数据隔离） | **PASS** | §6.2、`test_project_isolation_integration.py` |
| 导出可再导入、证据链完整 | **PASS** | §6.2 |
| 快照/恢复不丢数据、不重复建项 | **PASS** | §6.2 |
| 版本视图指向真实 RC8 版本链 | **PASS** | `list_versions` 复用 `revision_versions` |
| RC9 单元 + 集成测试全过 | **PASS** | 86 passed |
| RC6–RC8 无回归 | **PASS** | 306 passed（realnetwork 单列） |
| 未重复实现 RC6/RC8 领域能力 | **PASS** | 仅组织/聚合/隔离；领域模块零改动 |
| 未修改 RC1–RC8 既有验收成果 | **PASS** | 保护核验 §1 |
| 未伪造 DOI/页码/作者/来源/验证结果 | **PASS** | 验证状态如实镜像，不自行升级 |

**结论：RC9 —— PASS。**

## 9. 未解决问题 / 风险

1. **真实模型路径（环境 BLOCKED，跨阶段）**：RC6.4/RC6.5/RC7 的真实模型分析因凭据/端点不匹配受限；RC9 为确定性层，不依赖模型，此限制不阻塞 RC9。不得描述为真实模型验证已通过。
2. **项目级权限深度（待人工决策）**：当前实现为「本地单用户 + 项目归属边界 + 跨项目访问拒绝」的边界模型；是否引入多用户 RBAC 需项目负责人批准（见 RC9 计划 §9）。
3. **里程碑与 RC7 工作流阶段对齐**：`workflow_stage` 字段支持对齐，具体映射口径需确认。
4. **RC5.1 13 项既有测试失败**：明确范围外，未修，不伪装通过。
5. **文档工作流**：RC9 治理已确立主开发窗口 / 独立审核窗口；本报告为主开发窗口产出，独立审核窗口可复核。

## 10. 阶段交付状态

- RC9.1 项目元数据与生命周期（v19）：**PASS**
- RC9.2 研究计划与里程碑（v19）：**PASS**
- RC9.3 项目知识库与文献收藏（v20）：**PASS**
- RC9.4 项目进度追踪与研究日志（v20）：**PASS**
- RC9.5 版本、导入导出、多会话恢复（v21）：**PASS**
- RC9.6 项目级权限与数据隔离边界 + 整体验收：**PASS**

**RC9 验收通过。按任务要求，本阶段完成后停止，不自动进入 RC10。**

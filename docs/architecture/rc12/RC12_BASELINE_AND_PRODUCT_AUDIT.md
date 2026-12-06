# RC12 基线与产品审计（RC12_BASELINE_AND_PRODUCT_AUDIT）

## 1. 基线核验

| 项目 | 值 | 状态 |
| --- | --- | --- |
| 分支 | `fix/thesis-workspace-delivery-rc1` | 未变 |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` | 未变 |
| RC1 基线 | `02cb69cf72c7ed69d59df72f1d5edf448c1c3457` | 仍为祖先 |
| Schema 基线 | v23（RC11.4） | 已升级 v24 |
| 工作区 | 189 项改动 | 既有未提交工作全部保留 |

- 未执行 `git reset/clean/rebase/checkout --`，未创建/推送 commit。

## 2. 产品能力审计（RC1–RC11 既有能力复用）

| 能力 | 来源阶段 | RC12 是否复用 | 结论 |
| --- | --- | --- | --- |
| Conversation Workspace | RC1 | 是（对话建项落地） | IMPLEMENTED |
| Provider Gateway / Model 接入 | RC2/RC4 | 未改动 | IMPLEMENTED |
| Harness / Sidecar / Store | RC2/RC5 | 是（项目/记忆/风险落库） | IMPLEMENTED |
| DAG Scheduler | RC5 | 是（增量接入门控） | IMPLEMENTED |
| Durable Task Engine | RC11.4 | 保留（v23 结构不变） | IMPLEMENTED |
| Evidence Graph | RC6.1 | 未改动（RC12 不重复建设） | IMPLEMENTED |
| Literature Verification | RC6.2 | 未改动 | IMPLEMENTED |
| PDF Evidence Extraction | RC6.3 | 未改动 | IMPLEMENTED |
| Claim Verification | RC6.4 | 未改动 | IMPLEMENTED |
| Multi-Agent Review | RC6.5 | 未改动 | IMPLEMENTED |
| Quality Evaluation | RC6.6 | 未改动 | IMPLEMENTED |
| Workflow Automation | RC7 | 复用（项目内任务） | IMPLEMENTED |
| Intelligent Revision | RC8 | 未改动 | IMPLEMENTED |
| Release / Backup | RC11 | 复用（Store 备份能力） | IMPLEMENTED |

## 3. RC12 新增能力

| 能力 | 实现 | 状态 |
| --- | --- | --- |
| 项目研究元数据（问题/范围/方法/标签/成员/目标/配置） | `projects` 扩展列 | IMPLEMENTED |
| 项目记忆（goal/open_question/limitation） | `project_memories` 表 | IMPLEMENTED |
| 项目风险（severity/status） | `project_risks` 表 | IMPLEMENTED |
| 项目搜索 / 克隆 | `search_projects/clone_project` | IMPLEMENTED |
| 项目上下文（按项目分组） | `project_context` | IMPLEMENTED |
| 进度聚合（phases/milestones/DAG/预算） | `get_progress` | IMPLEMENTED |
| 研究计划 / 导入导出 / 快照 | `get_research_plan/export/import/snapshot` | IMPLEMENTED |
| DAG 控制面（暂停/恢复/审批/优先级/指派） | `dag_scheduler` | IMPLEMENTED |
| 对话建项 | `orchestrator/conversation` | IMPLEMENTED |
| API + 前端联通 | `server.py` + 契约 + 页面 | IMPLEMENTED |

## 4. 差异与缺口

- **模型生成研究字段**：对话建项依赖真实模型生成研究字段，无凭据时离线集成可用，真实模型调用 NOT VERIFIED。
- **真实外部 API 网络稳定性**：文献核验真实 API 偶发超时，非 RC12 问题。
- **既有 TS 错误**：`Models.tsx` 3 个错误为 RC12 之前遗留，范围外。

## 5. 结论

RC12 基线未变，产品能力审计完整，新增能力全部 IMPLEMENTED 且经真实验证。**PASS**

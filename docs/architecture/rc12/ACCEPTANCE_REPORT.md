# RC12 验收报告（ACCEPTANCE_REPORT）

## 1. 阶段概述

RC12 **Research Project Management** 在 RC11.7 冻结基线上完成科研项目管理内核，涵盖项目研究元数据、项目记忆、项目风险、进度聚合、DAG 工作流控制面、对话建项、API 与前端联通。全部使用真实数据库操作与真实执行验证。

## 2. 验收矩阵

| # | 验收标准 | 证据 | 结论 |
| --- | --- | --- | --- |
| 1 | 项目可创建、编辑、归档，具备研究元数据 | `create_project/update_project` + 集成测试 | **PASS** |
| 2 | 项目记忆（goal/open_question/limitation）可增删改查，项目隔离 | `project_memories` + 单元测试 | **PASS** |
| 3 | 项目风险可增查、状态流转 | `project_risks` + 单元测试 | **PASS** |
| 4 | 项目进度聚合（phases/milestones/DAG/预算）真实 | `get_progress` + 真实 `SUM` | **PASS** |
| 5 | DAG 节点控制字段持久化（优先级/指派/审批/输出/日志） | `upsert_dag_node` 修复 + 集成测试 | **PASS** |
| 6 | DAG 运行暂停/恢复、节点审批门控真实生效 | `pause/resume/approve_node` + E2E | **PASS** |
| 7 | 对话确认计划可创建带研究元数据的项目 | `orchestrator.confirm_plan` + E2E | **PASS** |
| 8 | API 路由完整、参数校验、错误类型明确 | `server.py` + E2E | **PASS** |
| 9 | 前端契约与后端同步（Web + Desktop） | `types.ts/live-client/client.rs` + tsc | **PASS** |
| 10 | Schema v24 迁移成功、幂等、可回滚、数据零丢失 | `MIGRATIONS[24]` + 迁移测试 | **PASS** |
| 11 | RC1–RC11 既有功能兼容、无回归 | 全量回归 480+250 | **PASS** |
| 12 | 项目级数据隔离、归档保护 | 安全审计 + E2E | **PASS** |
| 13 | RC12 专项测试全部通过 | 43 passed（36+7） | **PASS** |

## 3. 测试证据汇总

| 测试 | 结果 |
| --- | --- |
| RC12 单元 + 集成 | 36 passed |
| RC12 E2E（真实 sidecar + HTTP + SQLite） | 7 passed |
| 全量单元 | 480 passed, 1 skipped |
| 全量集成 | 250 passed, 4 skipped（1 真实 API 网络项单独标注，重跑通过） |
| 前端 tsc（RC12 文件） | 零错误 |

## 4. 数据兼容性验证

- v23 → v24 纯增量迁移，RC1–RC11 数据完整保留。
- 旧项目行（无研究字段）读回行为不变（默认值 `''` / `'[]'` / `'{}'`）。
- 迁移幂等：已升级库重复迁移为 no-op。
- 迁移可回滚：`migrate(to=23)` 完整回退。

## 5. 真实执行证据

- E2E 通过真实 sidecar 子进程启动服务，真实 HTTP 请求，真实 SQLite 落库，验证项目创建、记忆/风险持久化、DAG 门控。
- 预算统计来自真实 `llm_call_log` 聚合。
- 无静态 JSON / Mock 冒充数据库验证。

## 6. 未解决问题

- **真实模型计划字段（NOT VERIFIED）**：对话建项的模型生成研究字段依赖真实模型 API；无凭据时离线集成照常，最终模型调用部分标注 NOT VERIFIED，未伪报通过。
- **真实外部 API 网络偶发失败**：`test_literature_search_and_verify_hit_the_real_api` 全量运行时偶发超时，单独重跑通过，与 RC12 无关。
- **`Models.tsx` 既有 TS 错误**：RC12 之前已存在，范围外，未修改。

## 7. 结论

RC12 全部验收标准满足，专项与回归测试通过，数据兼容，真实执行验证到位。**PASS**。

> 验收通过后，按总纲可进入 **RC13（文献检索与知识引擎）**。本报告不自动启动 RC13，等待后续指令。

# RC19 Implementation

## 新增文件

| 文件 | 作用 |
| --- | --- |
| `runtime/thesis/collaboration.py` | `CollaborationService`、`ROLE_AGENTS`、状态常量 |
| `tests/unit/test_rc19_collaboration.py` | 9 项单元测试（含真实并发屏障与失败重试） |
| `tests/integration/test_rc19_collaboration_integration.py` | 4 项真实 sidecar HTTP 集成测试 |
| `docs/architecture/rc19/*` | 设计、迁移、测试与验收文档 |

## 修改文件

| 文件 | 变更 |
| --- | --- |
| `runtime/harness/agent_registry.py` | 新增 5 个审稿 Agent 定义与指令 |
| `runtime/thesis/review_engine.py` | 新增 `snapshot` / `run_role` / `detect_conflicts` / `persist_review` |
| `runtime/sidecar/store.py` | `SCHEMA_VERSION = 31`；`MIGRATIONS[31]`；协作运行/任务 CRUD |
| `runtime/sidecar/server.py` | `self.collaboration`；`_rc19_collaboration`；3 条路由；`StoreError` 处理 |
| `packages/contracts/ts/types.ts` | `CollaborationRun`、`CollaborationTask`、`CollaborationReviewResult` |
| `packages/contracts/ts/client.ts` | 3 个协作方法声明 |
| `apps/web/src/live-client.ts` | 协作 HTTP 方法 |
| `apps/desktop/src/client.ts` | 协作与 RC17/RC18 方法，经 `sidecar_request` 桥接 |
| `apps/desktop/src-tauri/src/lib.rs` | 新增 allow-list `sidecar_request` 命令 |

## 关键实现

- 所有 reviewer 共享同一份 `snapshot()`，避免并发读取时图状态漂移。
- 任务行在调度前创建（`pending`），执行后更新，历史可审计。
- `run_review` 先校验项目存在，未知项目/角色在写入前拒绝。
- 角色去重；未指定角色时运行全部 4 个。
- 协作运行 ID 使用 UUID，避免重复运行冲突。


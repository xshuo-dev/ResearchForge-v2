# RC20 Implementation

## 新增文件

| 文件 | 作用 |
| --- | --- |
| `runtime/thesis/research_loop.py` | `ResearchLoopService` 与 8 个步骤实现 |
| `tests/unit/test_rc20_research_loop.py` | 6 项单元测试 |
| `tests/integration/test_rc20_research_loop_integration.py` | 3 项真实 sidecar 集成测试 |
| `docs/architecture/rc20/*` | 设计与验收文档 |

## 修改文件

| 文件 | 变更 |
| --- | --- |
| `runtime/sidecar/store.py` | `SCHEMA_VERSION = 32`；`MIGRATIONS[32]`；闭环运行/步骤 CRUD |
| `runtime/sidecar/server.py` | `self.research_loop`；`_rc20_research_loop`；4 条路由 |
| `packages/contracts/ts/types.ts` | `ResearchLoopStep`、`ResearchLoopRun`、`ResearchLoopResult` |
| `packages/contracts/ts/client.ts` | 4 个闭环方法 |
| `apps/web/src/live-client.ts` | 闭环 HTTP 方法 |
| `apps/desktop/src/client.ts` | 闭环方法（经 `sidecar_request`） |

## 关键实现

- 步骤执行按固定 `STEPS` 顺序，每步独立捕获异常。
- `delivery` 读取同一次运行的步骤状态，而不是“最近一次运行”，避免串run。
- 导出后校验文件真实存在；不存在记 `failed`。
- 运行/步骤全部 append-only，恢复时更新状态而不删除历史。


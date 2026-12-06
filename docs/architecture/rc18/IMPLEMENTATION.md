# RC18 Implementation

## 新增文件

| 文件 | 作用 |
| --- | --- |
| `runtime/thesis/quality_gate.py` | `QualityGateService`、`QualityGateError`、裁决常量 |
| `tests/unit/test_rc18_quality_gate.py` | 11 项规则级单元测试 |
| `tests/integration/test_rc18_quality_gate_integration.py` | 4 项真实 sidecar HTTP 集成测试 |
| `docs/architecture/rc18/*` | 设计与验收文档 |

## 修改文件

| 文件 | 变更 |
| --- | --- |
| `runtime/sidecar/store.py` | `SCHEMA_VERSION = 30`；`MIGRATIONS[30]`；`add/get/list_quality_gate_run(s)`；`_quality_gate_row` |
| `runtime/sidecar/server.py` | `self.quality_gate`；`_rc18_quality_gate` 工厂；3 条路由 |
| `packages/contracts/ts/types.ts` | `ThesisQualityGateReason`、`ThesisQualityGateRun` |
| `packages/contracts/ts/client.ts` | 3 个质量门禁方法声明 |
| `apps/web/src/live-client.ts` | 质量门禁与 RC17 版本/写作运行的真实 HTTP 客户端方法 |
| `tests/unit/test_rc17_writing_engine.py` | 迁移断言改为向前兼容（`>= 29`、`== SCHEMA_VERSION`） |

## 关键实现点

- `run()` 先确认 thesis workspace 存在，否则抛 `QualityGateError`。
- `run_id = qg_<content-digest-12><uuid8>`：内容摘要可读，UUID 保证每次运行独立。
- `add_quality_gate_run` 使用 `INSERT`（非 `REPLACE`），配合 `PRIMARY KEY (project_id, run_id)` 保证追加语义。
- 引用状态直接读取 `work.verification`，不重新调用外部 API。
- 评分阈值默认 `3.0`，可由请求覆盖。


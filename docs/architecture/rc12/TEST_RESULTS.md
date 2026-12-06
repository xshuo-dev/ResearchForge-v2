# RC12 测试结果（TEST_RESULTS）

所有测试均使用真实数据库操作（真实 SQLite），无静态 JSON 或 Mock 冒充数据库验证。测试命令与原始结果如下。

## 1. RC12 专项测试

### 1.1 单元 + 集成测试

```
命令: .\.venv\Scripts\python.exe -m pytest tests/unit/test_rc12_project_management.py tests/integration/test_rc12_project_management_integration.py -q

结果: 36 passed in 6.30s
```

覆盖范围：
- 项目创建、查询、更新、搜索、克隆
- 项目记忆（add/list/get/update、project_context 项目隔离）
- 项目风险（add/list/set_status、枚举校验）
- 进度聚合（phases/milestones/DAG/budget）
- 研究计划、导入导出、快照
- DAG 节点控制字段、暂停/审批门控、优先级排序

### 1.2 E2E 集成测试（真实 Sidecar 子进程 + 真实 HTTP + 真实 SQLite）

```
命令: .\.venv\Scripts\python.exe -m pytest tests/integration/test_rc12_project_management_e2e.py -q

结果: 7 passed in 14.02s
```

覆盖范围：
- 通过真实 sidecar 子进程启动服务
- 通过真实 HTTP 请求创建/查询/更新项目
- 对话确认计划创建带研究元数据的项目
- DAG 审批门控与暂停/恢复真实生效
- 归档项目保护
- 项目记忆/风险真实落库并可读回

### RC12 专项合计

```
36 + 7 = 43 passed
```

## 2. 全量回归测试

### 2.1 单元测试全量

```
命令: .\.venv\Scripts\python.exe -m pytest tests/unit -q

结果: 480 passed, 1 skipped, 3 warnings in 118.92s
```

- 1 skipped 为需真实凭据/外部服务的测试，按设计跳过。
- RC12 相关单元测试全部包含在内。

### 2.2 集成测试全量

```
命令: .\.venv\Scripts\python.exe -m pytest tests/integration -q

结果: 1 failed, 250 passed, 4 skipped, 55 warnings in 191.15s
```

- 唯一失败项：`tests/integration/test_thesis_service.py::test_literature_search_and_verify_hit_the_real_api`。
- **根因**：真实外部 API（文献核验）网络偶发超时，非 RC12 代码问题。
- **验证**：单独重跑该测试 → `1 passed in 12.59s`。
- **结论**：与 RC12 无关，属网络稳定性问题，单独标注，不混入 RC12 通过率。

## 3. 前端类型检查

```
命令: tsc（packages/workbench-ui）

结果: RC12 相关文件（Projects.tsx / ConversationWorkspace.tsx / live-client.ts / client.ts / types.ts）零错误
```

- `packages/workbench-ui/src/components/pages/Models.tsx` 存在 3 个**既有** TS 错误，RC12 之前已存在，不在本次范围，未修改。

## 4. 测试覆盖矩阵

| 验收项 | 测试文件 | 结果 |
| --- | --- | --- |
| 项目创建/查询/更新/搜索 | test_rc12_project_management.py | PASS |
| 项目克隆（复制子实体） | test_rc12_project_management.py | PASS |
| 项目记忆 CRUD + 隔离 | test_rc12_project_management.py | PASS |
| 项目风险 CRUD + 状态流转 | test_rc12_project_management.py | PASS |
| 进度聚合（DAG/预算） | test_rc12_project_management.py | PASS |
| 研究计划/导入导出/快照 | test_rc12_project_management_integration.py | PASS |
| DAG 暂停/审批门控 | test_rc12_project_management_e2e.py | PASS |
| 对话建项端到端 | test_rc12_project_management_e2e.py | PASS |
| 真实 HTTP + 真实 SQLite | test_rc12_project_management_e2e.py | PASS |
| 迁移幂等/回滚 | test_preflight_durable.py + RC12 集成 | PASS |
| 全量单元回归 | tests/unit | PASS (480+1skip) |
| 全量集成回归 | tests/integration | PASS (250+4skip, 1 网络项单独标注) |

## 5. 结论

RC12 专项 43 项全部通过，全量回归无 RC12 相关回归，仅 1 项真实外部 API 网络偶发失败（单独重跑通过，与 RC12 无关）。**PASS**

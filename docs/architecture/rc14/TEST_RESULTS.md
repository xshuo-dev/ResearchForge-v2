# RC14 测试结果（TEST_RESULTS）

## 1. RC14 专项测试

命令：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_rc14_evidence_graph.py tests/integration/test_rc14_evidence_graph_integration.py -q
```

原始结果（2026-12-01 复跑）：
```
...........................                                              [100%]
27 passed in 3.80s
```

| 测试文件 | 项数 | 说明 |
| --- | --- | --- |
| `tests/unit/test_rc14_evidence_graph.py` | 24 passed | Paper/Q/Finding/Contradiction/AggregateVerdict/Graph/Migration 全覆盖 |
| `tests/integration/test_rc14_evidence_graph_integration.py` | 3 passed | 真实 Store 生命周期 + Schema 验证 + 双向关系 |

## 2. 全量回归

命令：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -q
.\.venv\Scripts\python.exe -m pytest tests/integration -q
```

原始结果（2026-12-01）：
```
tests/unit        -> 555 passed, 1 skipped, 3 warnings in 186.45s
tests/integration -> 281 passed, 4 skipped, 55 warnings in 210.35s
```

与 RC13 基线对比：

| 范围 | RC13 基线 | RC14 后 | 变化 |
| --- | --- | --- | --- |
| 单元测试 | 531 passed, 1 skipped | 555 passed, 1 skipped | +24（含 RC14 单元） |
| 集成测试 | 278 passed, 4 skipped | 281 passed, 4 skipped | +3（含 RC14 集成） |

**无回归**：RC1–RC13 既有测试全部保持通过。

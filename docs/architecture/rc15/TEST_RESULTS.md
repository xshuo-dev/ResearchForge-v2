# RC15 测试结果（TEST_RESULTS）

## RC15 专项测试

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_rc15_study_design.py tests/integration/test_rc15_study_design_integration.py -q
```

结果：
```
tests/unit/test_rc15_study_design.py         -> 19 passed
tests/integration/test_rc15_study_design_integration.py -> 5 passed
RC15 专项合计                                 -> 24 passed
```

| 测试文件 | 项数 | 说明 |
| --- | --- | --- |
| test_rc15_study_design.py | 19 | StudyDesign/Hypothesis/ExperimentDesign/ResearchGap CRUD、校验、状态白名单、关联、迁移 |
| test_rc15_study_design_integration.py | 5 | 全生命周期、claim 关联、项目隔离、v27 迁移、幂等 |

## 全量回归

```
tests/unit        -> 574 passed, 1 skipped, 3 warnings
tests/integration -> 286 passed, 4 skipped, 55 warnings
```

与 RC14 基线对比：

| 范围 | RC14 | RC15 | 变化 |
| --- | --- | --- | --- |
| 单元 | 555 passed | 574 passed | +19 |
| 集成 | 281 passed | 286 passed | +5 |

**无回归**：RC1–RC14 既有测试全部保持通过。

## 说明

- 首轮全量集成出现 `test_marketplace.py` 1 个顺序相关偶发 error；单独运行 7 passed，重跑全量集成 286 passed 干净，判定为既有测试的顺序偶发问题，非 RC15 引入。
- 全部测试使用真实 Store + SQLite，无 Mock 冒充。

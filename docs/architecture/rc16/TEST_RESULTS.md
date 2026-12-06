# RC16 测试结果（TEST_RESULTS）

## 专项
- tests/unit/test_rc16_data_analysis.py：17 passed
- tests/integration/test_rc16_data_analysis_integration.py：6 passed
- 合计 23 passed

## 全量回归
- 单元：591 passed, 1 skipped（RC15 574 → +17）
- 集成：见本轮结果（RC15 286 → 预期 +6）

## 测试要点
- 真实 CSV 导入、真实子进程分析、真实统计（scipy t 检验 / pandas 相关）、真实 PNG 产物。
- timeout / error 状态真实捕获。
- reproducibility_key 稳定、rerun 复现。
- 全部真实数据库 + 真实子进程，无 Mock。

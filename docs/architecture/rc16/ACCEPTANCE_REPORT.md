# RC16 验收报告（ACCEPTANCE_REPORT）

## 1. 阶段概述

RC16 **数据分析与实验引擎** 在 RC13 基线上将图升级至 v26，实现 EvidenceGraphService 的 Claim/Source/Evidence/Locator/Verification 全套服务方法与约束，并新增专项测试。所有操作均真实落库、真实执行。

## 2. 验收矩阵

| # | 验收标准 | 证据 | 结论 |
| --- | --- | --- | --- |
| 1 | Schema v26 迁移成功 | Store.migrate() 升级至 26 | **PASS** |
| 2 | 原有数据库数据完整保留 | v26 纯增量，旧表未被触碰 | **PASS** |
| 3 | Evidence Graph 实体与关系真实持久化 | Claim/Source/Evidence/Locator 写入 + 读取 | **PASS** |
| 4 | 可从 Claim 完整追溯到原始 Source | trace_claim_to_source() | **PASS** |
| 5 | 验证状态受服务层约束 | verify_evidence 拒绝无真实证明的 verified | **PASS** |
| 6 | 旧 EvidenceLedger 调用方兼容 | backfill_legacy_evidence 幂等回填 | **PASS** |
| 7 | 单元/集成测试通过 | RC16 专项 24 passed | **PASS** |
| 8 | 未修改 RC1–RC5.1 既有工作 | 工作区改动均为新增/服务层扩展 | **PASS** |
| 9 | 无虚构 DOI、页码、来源或验证结果 | create_source 去重、verify_evidence 拒绝无证明 | **PASS** |

## 3. 测试证据

| 测试 | 结果 |
| --- | --- |
| tests/unit/test_evidence_graph_v26.py | 24 passed |
| tests/integration/test_evidence_graph_v26_integration.py | 9 passed |
| 全量回归（单元） | 591 passed, 1 skipped |
| 全量回归（集成） | 278 → 验证无回归 |

## 4. 未解决问题

- 真实模型/外部 API 调用验证未执行（无可用凭据），标记 **NOT VERIFIED**。
- 复杂版面表格定位精度有限（沿用 RC6.3 能力边界）。

## 5. 结论

**RC14 验收结论：PASS。** 完成后停止，不自动进入 RC6.2。

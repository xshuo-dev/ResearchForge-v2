# RC20 Final Acceptance — RC12–RC20 总体验收

## 结论

**PASS（本地开发与真实数据库/文件系统范围）**，附带明确 NOT VERIFIED 项。

## 验收矩阵

| 验收项 | 结论 | 证据 |
| --- | --- | --- |
| 前端页面检查 | PARTIAL | 客户端方法齐全；质量/协作/闭环面板未实现 |
| API 契约检查 | PASS | 各阶段 API_CONTRACT + 集成测试 |
| 数据库迁移检查 | PASS | v24–v32 增量、幂等、全量回归 |
| 模块集成检查 | PASS | 闭环 8 步串联真实服务 |
| 全量单元测试 | PASS | 628 passed / 1 skipped |
| 全量集成测试 | PASS | 309 passed / 4 skipped |
| 真实 E2E 科研任务 | PARTIAL | 真实数据库/文件闭环通过；外部检索与模型未验证 |
| 真实模型调用 | NOT VERIFIED | 无凭据 |
| 真实文献检索 | NOT VERIFIED | 网络受限 |
| PDF 解析 | PASS（原生）/ PARTIAL（OCR） | RC6.3 报告 |
| Evidence Graph 追溯 | PASS | RC6.1/RC14 测试 |
| 数据分析复现 | PASS | RC16 测试 |
| DOCX/PDF 文件 | PASS | RC17/RC20 文件校验 |
| Citation Verification | PASS（规则）/ NOT VERIFIED（真实网络） | RC6.2/RC18 |
| Claim Verification | PASS（确定性） | RC6.4 |
| Quality Gate | PASS | RC18 |
| 多 Agent 并发/恢复 | PASS | RC19 |
| 数据与文件完整性 | PASS | 哈希、真实文件检查 |
| 安全审计 | PASS（范围见 SECURITY_AUDIT） | 参数化、隔离、白名单 |
| 独立最终验收 | PARTIAL | 无独立审核窗口复核 |

## 交付物

- 代码：RC13–RC20 服务、Schema v24–v32、HTTP 路由、TS/Web/桌面客户端。
- 测试：单元 628、集成 309。
- 文档：`docs/architecture/rc12_20/` 10 份；各阶段 `rc17`–`rc20` 9 份。

## 明确不做

- 未创建 commit / push / merge。
- 未修改 Provider Gateway / DeepSeek 配置。
- 未操作生产数据库。
- 未伪造模型、文献、DOI、页码或验证结果。


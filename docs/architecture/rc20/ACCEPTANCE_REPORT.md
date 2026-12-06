# RC20 Acceptance Report — 完整科研闭环

## 交付

- `ResearchLoopService`：8 步闭环、状态机、断点恢复
- Schema v32（`research_loop_runs`、`research_loop_steps`）
- 4 条 HTTP 路由
- TS / Web / 桌面客户端
- 9 项专项测试（6 单元 + 3 集成）

## 验收矩阵

| 验收项 | 结论 | 证据 |
| --- | --- | --- |
| 端到端 8 步编排 | PASS | 全链路测试 completed |
| 真实数据库持久化 | PASS | run/steps 写入真实 SQLite |
| 缺失输入不伪造 | PASS | blocked + 原因 |
| 质量门禁接入 | PASS | 调用 RC18，非 PASS 阻断交付 |
| 多 Agent 审稿接入 | PASS | 调用 RC19，记录 reviewRunId |
| 真实文件交付 | PASS | DOCX 文件存在且非空 |
| 断点恢复 | PASS | resume 后 literature completed |
| 历史可追溯 | PASS | 列表/详情测试 |
| 迁移幂等 | PASS | v32 单元测试 |
| 真实模型 / 外部检索 / UI | NOT VERIFIED | 环境与范围限制 |

## 结论

**PASS（闭环编排与持久化）**。端到端流程在真实 sidecar、真实 SQLite 与真实文件系统上验证；依赖外部模型与网络的环节明确标记 NOT VERIFIED，未以模拟结果冒充。


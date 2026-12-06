# RC14 实现说明（IMPLEMENTATION）

## 修改文件清单

| 文件 | 修改内容 |
| --- | --- |
| `runtime/sidecar/store.py` | SCHEMA_VERSION 25→26；MIGRATIONS[26] v26 迁移（7 新表+9索引 up/down）；Store 新增 30+ 底层方法（create/get/list/link/reverse lookup + aggregate verdict） |
| `runtime/thesis/evidence_graph.py` | EvidenceGraphService 新增 ~50 行：Paper/ResearchQuestion/Finding/Contradiction/AggregateVerdict CRUD + get_research_graph 全量查询；不引入 LLM，纯存储与图逻辑 |

## 关键实现决策

- **纯增量**：所有迁移语句为 CREATE TABLE IF NOT EXISTS 或索引追加，RC1–RC13 数据零改动
- **双向关系**：paper_claims 和 question_claims 支持正反查（反向 SQL JOIN）
- **验证约束**：record_aggregate_claim_verdict(SUPPORTS) 检查所有引用证据的 verification_status，未验证的抛 VerificationError
- **append-only**：contradictions/aggreagate_verdicts/history 都是 append-only，历史不被覆盖
- **项目隔离**：所有实体以 project_id 为主键一部分，跨项目不可见

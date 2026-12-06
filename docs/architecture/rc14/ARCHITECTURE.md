# RC14 架构设计（ARCHITECTURE）

## 1. 阶段目标

RC14 Research-grade Evidence Graph：在 RC6.1 已有 Claim/Source/Evidence/Locator/Citation/Verification 基础上，增量补充 Paper、ResearchQuestion、Finding、Contradiction 实体及多证据联合验证能力。

## 2. 新增实体

### Paper
高级出版物分组，一个 Source 可能是论文的一个章节或数据集。含 paper_id/title/authors/year/doi/venue/kind。

### ResearchQuestion
项目研究的问题。含 question_id/text/kind。与 Claim 形成双向多对多关系。

### Finding
研究结论。含 finding_id/claim_id/statement/confidence。置信度与验证状态分开存储。

### Contradiction
记录两个 Findings 的矛盾，保留为 open 供人工裁决而非多数投票解决。含 contradiction_id/finding_a/finding_b/detail/status。

## 3. 新增关系表

- **paper_claims**: Paper --cites--> Claim（多对多）
- **question_claims**: ResearchQuestion --answered_by--> Claim（多对多）
- **aggregate_claim_verdicts**: Claim 的全局多证据联合验证结果（append-only）

## 4. 服务层方法

| 方法 | 职责 |
| --- | --- |
| create_paper/get_paper/list_papers/link_paper_claim/papers_for_claim | Paper CRUD + Paper<->Claim 双向关系 |
| create_research_question/get_research_question/list_research_questions/link_question_claim/questions_for_claim/claims_for_question | ResearchQuestion CRUD + Q<->C 双向关系 |
| create_finding/get_finding/list_findings | Finding CRUD |
| create_contradiction/get_contradiction/list_contradictions | Contradiction CRUD + status 过滤 |
| record_aggregate_claim_verdict/get_aggregate_verdict/list_aggregate_verdicts | 多证据联合验证 |
| get_research_graph | 项目级全量图查询 |

## 5. 约束保证

- SUPPORTS 必须引用已验证的证据，否则抛 VerificationError
- append-only：历史记录从不覆盖
- 双向索引支持反向查询
- DOI/作者/验证状态不伪造

## 6. 复用关系

- 完全复用 RC6.1 Claim/Source/Evidence/Locator
- 复用 RC6.4 CLAIM_VERDICTS 和 VERIFICATION_STATES
- 不改任何既有表结构或外键语义

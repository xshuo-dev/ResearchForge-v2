# RC14 API 契约（API_CONTRACT）

## 数据模型

- **Paper**: paper_id/project_id/title/authors/year/doi/venue/kind/created_at
- **ResearchQuestion**: question_id/project_id/text/kind/created_at
- **Finding**: finding_id/project_id/claim_id/statement/confidence/created_at
- **Contradiction**: contradiction_id/project_id/finding_a/finding_b/detail/status/created_at
- **AggregateClaimVerdict**: verdict_id/project_id/claim_id/result/reason/evidence_ids/rule_version/model/created_at

## 服务方法契约

EvidenceGraphService 通过 store 层暴露以下方法：

- create_paper(project_id, paper_id, *, title, authors, year, doi, venue, kind, created_by)
- get_paper/list_papers/papers_for_claim(project_id, claim_id)
- link_paper_claim(project_id, paper_id, claim_id) -> {linked: true}

- create_research_question(project_id, question_id, *, text, kind, created_by)
- get_research_question/list_research_questions/questions_for_claim(project_id, claim_id)
- claims_for_question(project_id, question_id)
- link_question_claim(project_id, question_id, claim_id) -> {linked: true}

- create_finding(project_id, finding_id, *, claim_id, statement, confidence, created_by)
- get_finding/list_findings(project_id, claim_id=None)

- create_contradiction(project_id, contradiction_id, *, finding_a, finding_b, detail, status, created_by)
- get_contradiction/list_contradictions(project_id, status=None)

- record_aggregate_claim_verdict(project_id, claim_id, result, reason, *evidence_ids, rule_version, model, verdict_id)
- get_aggregate_verdict/list_aggregate_verdicts(project_id, claim_id=None)

- get_research_graph(project_id) -> {papers, researchQuestions, findings, contradictions, claims, counts}

## 错误类型

- EvidenceGraphError: 无效参数、未知 verdict、重复实体
- DuplicateEntityError: ID 冲突
- NotFoundError: 实体不存在
- VerificationError: SUPPORTS 引用了未验证的证据

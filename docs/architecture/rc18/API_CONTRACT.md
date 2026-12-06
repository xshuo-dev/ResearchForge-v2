# RC18 API Contract

所有路由需要 `X-RF-Token`。

## POST `/v1/thesis/{projectId}/quality-gate`

请求：

```json
{
  "paperRef": "paper-1",
  "requireVerifiedCitations": false,
  "minQualityScore": 3.0,
  "createdBy": "user"
}
```

响应 `200`：

```json
{
  "gate": {
    "runId": "qg_ab12cd34ef56_1a2b3c4d",
    "projectId": "prj_...",
    "paperRef": "paper-1",
    "verdict": "NEEDS_REVISION",
    "reasons": [{"code": "empty_chapters", "detail": "2 chapter(s) have an empty body"}],
    "citationSummary": {"total": 0, "verified": 0, "unverified": 0, "mismatch": 0, "withoutDoi": 0},
    "claimSummary": {"total": 0, "byStatus": {}, "withoutSource": 0, "simulated": 0, "locatorGaps": 0},
    "qualityRunId": "",
    "createdAt": "2026-12-01T...",
    "createdBy": "user",
    "chapterSummary": {"total": 3, "empty": 2},
    "quality": null,
    "rework": [{"kind": "empty_chapter", "target": "ch_...", "reason": "the chapter body is empty"}]
  }
}
```

## GET `/v1/thesis/{projectId}/quality-gate/runs?limit=50`

响应 `200`：`{"runs": [ ...历史运行（不含 chapterSummary/quality/rework 快照） ]}`

## GET `/v1/thesis/{projectId}/quality-gate/runs/{runId}`

- `200`：`{"run": {...}}`
- 未知 `runId`：非 200，`{"error": "..."}`
- 无 thesis workspace：非 200，`{"error": "no thesis workspace for project ..."}`

## 契约常量

`verdict ∈ {PASS, NEEDS_REVISION, BLOCKED}`

`reason.code ∈ {citation_mismatch, unverified_citations, claim_without_source, simulated_claim, locator_gap, no_claims, empty_chapters, quality_unassessed, quality_below_threshold}`


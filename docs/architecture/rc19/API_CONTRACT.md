# RC19 API Contract

所有路由需要 `X-RF-Token`。

## POST `/v1/thesis/{projectId}/collaboration/review`

请求：

```json
{
  "paperRef": "paper.md",
  "roles": ["literature-reviewer", "data-reviewer"],
  "maxWorkers": 4,
  "maxRetries": 1,
  "createdBy": "tester"
}
```

响应 `200`：

```json
{
  "run": {
    "runId": "col_...",
    "projectId": "prj_...",
    "paperRef": "paper.md",
    "state": "completed",
    "reviewerCount": 2,
    "taskCount": 2,
    "failedTasks": 0,
    "totalTokens": 0,
    "estimatedCostUsd": 0,
    "executionMode": "deterministic",
    "reviewRunId": "rvw_...",
    "createdAt": "...",
    "finishedAt": "...",
    "createdBy": "tester"
  },
  "tasks": [
    {
      "taskId": "tsk_...",
      "agentId": "literature-reviewer",
      "role": "literature-reviewer",
      "state": "completed",
      "attempts": 1,
      "elapsedMs": 3,
      "findingCount": 2,
      "error": ""
    }
  ],
  "review": { "runId": "rvw_...", "findings": [], "conflicts": [] }
}
```

## GET `/v1/thesis/{projectId}/collaboration/runs?limit=50`

响应 `200`：`{"runs": [ ... ]}`

## GET `/v1/thesis/{projectId}/collaboration/runs/{runId}`

响应 `200`：`{"run": {...}, "tasks": [...], "review": {...}}`

错误：

- 未知项目 → 非 200，`{"error": "unknown project ..."}`
- 未知角色 → 非 200，`{"error": "unknown reviewer role: ..."}`
- 未知 runId → 非 200，`{"error": "unknown collaboration run: ..."}`

## 状态

`run.state ∈ {running, completed, partial}`

`task.state ∈ {pending, completed, failed}`


# RC20 API Contract

所有路由需要 `X-RF-Token`。

## POST `/v1/thesis/{projectId}/research-loop`

请求：

```json
{"topic": "catalyst", "paperRef": "paper.md", "format": "docx", "createdBy": "tester"}
```

响应 `200`：

```json
{
  "run": {
    "runId": "loop_...",
    "state": "completed",
    "stepCount": 8,
    "completedSteps": 8,
    "blockedSteps": 0,
    "failedSteps": 0,
    "options": {"exportFormat": "docx"},
    "createdAt": "...",
    "finishedAt": "..."
  },
  "steps": [
    {
      "stepId": "stp_...",
      "name": "literature",
      "state": "completed",
      "detail": {"works": 1, "searchRuns": 1},
      "error": ""
    }
  ]
}
```

## POST `/v1/thesis/{projectId}/research-loop/runs/{runId}/resume`

重新执行未完成步骤，返回同样的 `{run, steps}`。

## GET `/v1/thesis/{projectId}/research-loop/runs?limit=50`

`{"runs": [...]}`。

## GET `/v1/thesis/{projectId}/research-loop/runs/{runId}`

`{"run": {...}, "steps": [...]}`。

## 错误

- 未知项目 / 无论文工作区 / 不支持的格式 → 非 200，`{"error": "..."}`
- 未知 runId → 非 200

## 步骤名

`literature, evidence, design, analysis, writing, quality, collaboration, delivery`

## 步骤状态

`pending, running, completed, blocked, failed`


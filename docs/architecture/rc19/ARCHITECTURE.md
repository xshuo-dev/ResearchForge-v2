# RC19 Architecture — 多 Agent 协同

## 分层

```
HTTP (runtime/sidecar/server.py)
  POST /v1/thesis/{projectId}/collaboration/review
  GET  /v1/thesis/{projectId}/collaboration/runs
  GET  /v1/thesis/{projectId}/collaboration/runs/{runId}
        │
        ▼
CollaborationService (runtime/thesis/collaboration.py)
  ├── 校验项目 / 角色
  ├── ReviewEngine.snapshot()      一次不可变图快照
  ├── ThreadPoolExecutor           角色级并发
  │     └── ReviewEngine.run_role()  单角色执行 + 重试
  ├── ReviewEngine.detect_conflicts()
  └── ReviewEngine.persist_review()
        │
        ▼
Store: collab_runs / collab_tasks + review_runs / review_findings / review_conflicts
```

## 角色与 Agent 绑定

| Reviewer | Agent ID |
| --- | --- |
| Literature Reviewer | `literature-reviewer` |
| Evidence Reviewer | `evidence-reviewer` |
| Methodology Reviewer | `methodology-reviewer` |
| Data Reviewer | `data-reviewer` |

`review-orchestrator` 作为编排角色注册，实际编排由 `CollaborationService` 执行。

## 失败与恢复

1. 单角色异常 → 按 `max_retries` 重试。
2. 重试耗尽 → task `state=failed`，记录 `error` 与 `attempts`。
3. 同时生成一条 `critical` / `reviewer_error` finding，进入最终报告。
4. 协作运行 `state=partial`，`failedTasks>0`，绝不伪装 `completed`。
5. 其他角色结果照常持久化。

## 成本

当前 reviewer 是确定性规则引擎，不调用模型，因此 `totalTokens=0`、`estimatedCostUsd=0`。字段为未来模型型 reviewer 预留，禁止填造。


# RC18 Architecture — 论文质量门禁

## 分层

```
HTTP (runtime/sidecar/server.py)
  POST /v1/thesis/{projectId}/quality-gate
  GET  /v1/thesis/{projectId}/quality-gate/runs
  GET  /v1/thesis/{projectId}/quality-gate/runs/{runId}
        │
        ▼
QualityGateService (runtime/thesis/quality_gate.py)
  ├── citation summary  ← thesis_documents(kind=work)
  ├── claim summary     ← thesis_documents(kind=claim)
  ├── chapter summary   ← thesis_chapters
  └── optional evaluator ← RC6.6 QualityEvaluator(EvidenceGraphService)
        │
        ▼
Store.add_quality_gate_run / get / list (append-only)
        │
        ▼
SQLite quality_gate_runs (schema v30)
```

## 设计原则

1. **门禁是规则引擎，不是模型自评。** 所有裁决来自数据库中的结构化事实。
2. **追加式历史。** 每次运行生成新的 `run_id`，旧记录永不更新或删除。
3. **可解释。** 每条 `reason` 带 `code` 与 `detail`；返工项带 `kind` / `target` / `reason`。
4. **评分可选且不致命。** RC6.6 evaluator 异常时门禁继续运行，只记录“未评分”。
5. **失败即阻断。** 无来源 claim、引用 mismatch 属于 `BLOCKED`，不会被降级为通过。

## 裁决优先级

```
BLOCKED > NEEDS_REVISION > PASS
```

- `BLOCKED`：引用与注册表冲突、无来源 claim、（可选）存在未核验引用。
- `NEEDS_REVISION`：模拟数据 claim、locator 缺失、空章节、无 claim、评分缺失或低于阈值。
- `PASS`：以上均不成立。


# RC17 API 契约（API_CONTRACT）

## 新增 HTTP 路由（/v1 前缀，需 `X-RF-Token`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/thesis/{projectId}/chapters/{chapterId}/versions` | 章节版本列表（不含 body，含 `bodySha256`） |
| GET | `/thesis/{projectId}/chapters/{chapterId}/versions/{versionId}` | 单个版本（含 `body`） |
| POST | `/thesis/{projectId}/chapters/{chapterId}/versions/{versionId}/restore` | 追加式恢复（历史不删除） |
| GET | `/thesis/{projectId}/writing-runs?chapterId=&limit=` | 写作历史（倒序） |

## 变更路由

| 方法 | 路径 | 变更 |
| --- | --- | --- |
| POST | `/thesis/{projectId}/export` | body 新增 `format: "docx" \| "pdf"`（默认 docx）；非法格式返回 400 |

## 响应 Schema（camelCase）

### ThesisChapterVersion

```json
{
  "versionId": "cv_...",
  "projectId": "prj_...",
  "chapterId": "ch_intro",
  "version": 1,
  "title": "引言",
  "body": "...",
  "bodySha256": "…",
  "createdAt": "2026-12-01T…",
  "createdBy": "ai:draft"
}
```

列表响应省略 `body`，仅保留哈希；单版本响应包含 `body`。

### ThesisWritingRun

```json
{
  "runId": "wr_...",
  "projectId": "prj_...",
  "chapterId": "ch_intro",
  "kind": "chapter",
  "mode": "draft",
  "model": "deepseek-flash",
  "provider": "deepseek",
  "promptTokens": 13,
  "completionTokens": 21,
  "totalTokens": 34,
  "elapsedMs": 812,
  "saved": true,
  "outputSha256": "…",
  "createdAt": "2026-12-01T…"
}
```

### 恢复响应

```json
{"restored": {"chapterId": "ch_intro", "version": 3, "restoredFrom": "cv_...", "body": "..."}}
```

## 错误契约

| 场景 | 状态码 | 说明 |
| --- | --- | --- |
| 未知版本 ID | 400/404 | `StoreError` → `ThesisServiceError`，响应含 `error` |
| 版本不属于该章节 | 400 | 明确拒绝 |
| 不支持的导出格式 | 400 | `unsupported export format: ...` |
| 无模型凭据/模型失败 | 400 | 真实错误信息，绝不返回伪造正文 |

## TypeScript 契约

- `ThesisChapterVersion`、`ThesisWritingRun` 已加入 `packages/contracts/ts/types.ts`。
- `ResearchForgeClient` 新增：`thesisChapterVersions`、`thesisChapterVersion`、
  `thesisRestoreChapterVersion`、`thesisWritingRuns`。

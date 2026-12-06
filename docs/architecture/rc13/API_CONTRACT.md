# RC13 API 契约（API_CONTRACT）

## 1. HTTP 路由（Sidecar）

### 文献检索

| 方法 | 路径 | 请求体 | 响应 |
| --- | --- | --- | --- |
| POST | `/projects/{id}/literature/search` | `{query, providers?, limit?, collect?, strategy?, keywords?}` | `{search: {...}}` |
| POST | `/projects/{id}/literature/doi` | `{doi, providers?, collect?}` | `{fetch: {...}}` |
| GET | `/projects/{id}/literature/search-history?limit=N` | — | `{history: [...]}` |
| POST | `/projects/{id}/literature/{itemId}/read` | `{text?}` | `{reading: {...}}` |
| POST | `/projects/{id}/literature/upload` | `{kind: "pdf"|"docx", filename, data(base64), doi?, url?}` | `{document: {...}}` |

### 文献笔记

| 方法 | 路径 | 请求体 | 响应 |
| --- | --- | --- | --- |
| GET | `/projects/{id}/collect/{itemId}/notes` | — | `{notes: [...]}` |
| POST | `/projects/{id}/collect/{itemId}/notes` | `{body, kind?}` | `{note: {...}}` |
| PUT | `/projects/{id}/collect/{itemId}/notes/{noteId}` | `{body, kind?}` | `{note: {...}}` |
| DELETE | `/projects/{id}/collect/{itemId}/notes/{noteId}` | — | `{removed: noteId}` |

## 2. 错误契约

| 场景 | HTTP 状态 | 响应 |
| --- | --- | --- |
| 参数非法 / ProjectError | 400 | `{error: message}` |
| 未知项目或集合项 | 404 | `{error: "unknown project / collection item"}` |
| 上传 kind 非 pdf/docx | 400 | `{error: "kind must be 'pdf' or 'docx'"}` |
| base64 非法 | 400 | `{error: "invalid base64 document: ..."}` |

## 3. 客户端契约（TypeScript）

`packages/contracts/ts/client.ts` 定义以下方法：

```ts
searchLiterature(projectId, request)      // 多源检索
fetchLiteratureByDoi(projectId, request)  // DOI 精确查询
listLiteratureWorks(projectId)            // 文献库列表（走 /knowledge-base）
listLiteratureSearchHistory(projectId, limit?)
listLiteratureNotes / addLiteratureNote / updateLiteratureNote / removeLiteratureNote
readLiterature(projectId, itemId, request)
uploadLiteratureDocument(projectId, request)
```

## 4. 数据模型

- `LiteratureWork`：文献统一模型，含 title/authors/year/venue/doi/abstract/keywords/citation_count/literature_type/data_source/source_trust/quality_score/url。
- `LiteratureSearchRecord`：检索历史，含 search_id/query/strategy/providers/result_count/elapsed_ms/status。
- `LiteratureNote`：阅读笔记，含 note_id/body/kind/created_at/updated_at。
- `LiteratureReading`：阅读结果，含字段（research_question/method/experimental_design/results/limitations/future_directions）、grounded 状态、置信度。
- `LiteratureDocument`：文档导入结果，含 document_id/kind/title/sha256/page_count/text_available/pages。

## 5. 语义约束

- 检索结果是**候选**，绝不标注为已验证来源；验证状态以核验记录为准。
- `collect=true` 时去重写入集合，元数据来自真实数据源，不伪造。
- 阅读未命中内容标 `ungrounded`、置信度 0；模型失败抛错，不伪造。

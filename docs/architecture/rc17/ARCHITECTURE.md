# RC17 架构（ARCHITECTURE）

## 定位

RC17 补齐论文写作引擎的三处真实缺口，不重建已有能力：

```
HTTP (runtime/sidecar/server.py)
  POST /v1/thesis/{id}/outline                 -> ThesisService.outline
  POST /v1/thesis/{id}/chapters/{cid}/write    -> ThesisService.write_chapter
  GET  /v1/thesis/{id}/chapters/{cid}/versions -> 版本历史（只读列表）
  GET  /v1/thesis/{id}/chapters/{cid}/versions/{vid} -> 单版本（含 body）
  POST /v1/thesis/{id}/chapters/{cid}/versions/{vid}/restore -> 追加式恢复
  GET  /v1/thesis/{id}/writing-runs            -> 写作历史
  POST /v1/thesis/{id}/export {format}         -> DOCX / PDF
        │
ThesisService (runtime/thesis/service.py)
  ├─ ThesisWriter (runtime/thesis/writing.py)  —— 共享 DeepSeek provider，无第二客户端
  ├─ 版本历史：thesis_chapter_versions（append-only）
  ├─ 写作记录：thesis_writing_runs（append-only）
  └─ 导出：docx.py（python-docx）/ pdf_export.py（reportlab）
        │
Store (runtime/sidecar/store.py, schema v29)
```

## 关键设计决策

1. **追加式版本链**：`save=True` 时先快照旧正文（`created_by=before_ai_save`），
   写入新正文后再追加新版本（`created_by=ai:<mode>`）。恢复旧版本同样先快照当前
   正文、再追加 `restore:<versionId>`，任何路径都不删除历史。
2. **写作记录只记录真实调用**：`thesis_writing_runs` 由服务层在模型调用成功后写入，
   包含 model/provider/token 用量/耗时/输出 sha256；模型失败时抛出
   `ThesisServiceError`，不产生记录、不伪造成功。
3. **PDF 导出真实性**：reportlab 生成后校验 `%PDF` 文件头；渲染失败或依赖缺失抛
   `PdfExportError` → `ThesisServiceError`，绝不返回假的 PDF 路径。
   中文使用 CID 字体 `STSong-Light`；注册失败时回退 Helvetica 并在结果 `extra` 中注明。
4. **契约 camelCase**：HTTP 层通过 `_thesis_version_json` / `_thesis_writing_run_json`
   把库内 snake_case 行转为 camelCase，与既有 thesis API 保持一致。

## 数据流（保存一章）

1. `ThesisService.write_chapter(..., save=True)` 调用 `ThesisWriter`（真实 provider）。
2. 成功后：追加旧版本快照 → `save_thesis_chapter`（version+1）→ 追加新版本。
3. 写入 `thesis_writing_runs`（saved=1）。
4. 写 audit 事件 `thesis_chapter_ai_saved`。

## 边界

- 不修改 Agent Loop、DAG Scheduler、Provider Gateway。
- 不引入第二模型客户端；`ThesisWriter` 复用 `runtime.llm_provider`。
- 不实现前端面板（本轮标记 NOT VERIFIED）。

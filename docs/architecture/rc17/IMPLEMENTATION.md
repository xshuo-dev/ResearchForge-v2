# RC17 实现（IMPLEMENTATION）

## 修改文件清单

| 文件 | 变更 |
| --- | --- |
| `runtime/sidecar/store.py` | `SCHEMA_VERSION` 28→29；新增迁移 29；新增 5 个方法：`add_thesis_chapter_version`、`get_thesis_chapter_version`、`list_thesis_chapter_versions`、`create_thesis_writing_run`、`get_thesis_writing_run`、`list_thesis_writing_runs` |
| `runtime/thesis/service.py` | `outline`/`write_chapter` 记录写作运行；`save=True` 追加版本链；新增 `_append_chapter_version`、`_record_writing_run`、`chapter_versions`、`chapter_version`、`restore_chapter_version`、`writing_runs`；`export` 支持 `format="docx"|"pdf"` |
| `runtime/thesis/pdf_export.py` | 新增：reportlab PDF 生成（CID 中文字体、`%PDF` 头校验、sha256） |
| `runtime/sidecar/server.py` | 新增 4 条 RC17 路由；`export` 透传 `format`；新增 camelCase 序列化助手 |
| `packages/contracts/ts/types.ts` | 新增 `ThesisChapterVersion`、`ThesisWritingRun` |
| `packages/contracts/ts/client.ts` | 新增 4 个客户端方法；`thesisExport` 增加 `format` |
| `tests/unit/test_rc17_writing_engine.py` | 新增 11 项专项单元测试 |
| `tests/integration/test_rc17_writing_engine_integration.py` | 新增 6 项真实 HTTP 集成测试 |
| `docs/architecture/rc17/*` | 9 份阶段文档 |

## 未修改（保护确认）

- `runtime/harness/*`（Agent Loop / DAG Scheduler / AgentRunner）零改动。
- Provider Gateway 与 DeepSeek 配置零改动。
- RC1–RC16 的表结构与数据零改动（v29 纯增量）。

## 关键实现片段

### 版本链（service.py）

```python
if save:
    self._append_chapter_version(..., created_by="before_ai_save")   # 旧正文快照
    saved = self.store.save_thesis_chapter(..., version=chapter.version + 1)
    self._append_chapter_version(..., created_by=f"ai:{mode}")       # 新正文
```

### PDF 导出真实性（pdf_export.py）

```python
document.build(story)
payload = target.read_bytes()
if not payload.startswith(b"%PDF"):
    target.unlink(missing_ok=True)
    raise PdfExportError("reportlab did not produce a valid PDF header")
```

### 路由（server.py）

```python
if rest == ["writing-runs"] and method == "GET":
    return HTTPStatus.OK, {"runs": [_thesis_writing_run_json(r) for r in ...]}
```

## 兼容性

- `ThesisService.export` 新增参数 `format`，默认 `"docx"`，既有调用行为不变。
- 旧数据库迁移到 v29 后，`thesis_chapters`/`thesis_documents` 原数据不变；
  历史版本表初始为空，首次保存后才开始积累。

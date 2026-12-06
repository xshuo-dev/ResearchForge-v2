# RC13 安全审计（SECURITY_AUDIT）

## 1. 审计范围

RC13 新增/修改的后端（store.py、server.py、project_manager.py、literature*.py、document_import.py）与前端（contracts、live-client、Tauri 命令、LiteratureLibrary.tsx）。

## 2. 数据隔离

- 检索历史表 `literature_search_history` 主键含 `project_id`，跨项目不可见。
- 文献笔记表 `literature_notes` 主键含 `project_id + item_id`，两个项目无法互相读取笔记。
- 所有服务方法首行校验项目存在（`store.get_project`），未知项目返回 404。

## 3. 输入校验

- 上传接口校验 `kind ∈ {pdf, docx}`，非法返回 400。
- base64 文档解码使用 `validate=True`，非法数据返回 400 且不落盘。
- 上传文件写入项目工作区，路径由 `_require_root(project_id)` 约束，避免路径穿越。
- 检索参数（providers/limit/strategy）均有边界校验，非法值回退默认。

## 4. 不伪造保证

- 检索结果仅作候选，不写验证状态；验证以核验记录为准。
- 阅读确定性提取未命中标 `ungrounded`、置信度 0；模型失败抛 `ReaderError`。
- 扫描 PDF 标 `text_available=false`；印刷页码未知标 `unavailable`。
- sha256、页码、章节、段落均真实计算或提取，不编造。

## 5. 外部依赖风险

- 四个数据源（Crossref/OpenAlex/Semantic Scholar/arXiv）为只读，无写入风险。
- 检索历史落库保留原始数据源与状态，可审计。
- 网络失败记录为错误状态，不与"文献不存在"混淆。

## 6. 密钥与配置

- RC13 未修改 Provider Gateway、未修改 DeepSeek 官方 API 配置。
- 模型阅读依赖现有 provider 工厂，无凭据时服务层降级确定性阅读，不泄露凭据。

## 7. 审计结论

| 项目 | 结论 |
| --- | --- |
| 数据隔离 | PASS |
| 输入校验 | PASS |
| 不伪造保证 | PASS |
| 外部依赖 | PASS |
| 密钥安全 | PASS |

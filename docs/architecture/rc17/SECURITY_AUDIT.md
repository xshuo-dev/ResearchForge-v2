# RC17 安全审计（SECURITY_AUDIT）

## 范围

RC17 新增/修改：`store.py`（v29 迁移与 CRUD）、`thesis/service.py`（版本与写作记录）、
`thesis/pdf_export.py`（PDF 生成）、`server.py`（4 条路由与导出参数）。

## 检查项与结论

| # | 检查项 | 结论 | 证据 |
| --- | --- | --- | --- |
| 1 | SQL 注入 | 通过 | 全部使用 `?` 参数绑定；无字符串拼接 SQL |
| 2 | 跨项目越权 | 通过 | 所有读写均带 `project_id` 条件；`restore`/`version` 校验 `chapter_id` 归属 |
| 3 | 路径穿越 | 通过 | 导出目录固定为 `<project.root>/thesis`；`stem` 仅用于文件名拼接（既有行为） |
| 4 | 密钥泄漏 | 通过 | 不新增环境变量读取；`ThesisWriter` 沿用 `runtime.llm_provider`，key 不入库、不返回 |
| 5 | 伪造验证/生成 | 通过 | 写作记录仅在真实模型调用成功后写入；PDF 校验 `%PDF` 头；失败即抛错 |
| 6 | 历史篡改 | 通过 | 版本表与写作记录均为 insert-only，无 update/delete 接口 |
| 7 | 资源滥用 | 部分 | PDF 生成在进程内同步执行；未设页数上限（与既有 DOCX 导出一致）。记为已知限制 |
| 8 | 令牌/凭据入库 | 通过 | `thesis_writing_runs` 仅存 model/provider/token 计数，不含 API key |

## 已知风险

- 超长章节的 PDF 渲染耗时随页数线性增长；未加配额（沿用既有导出路径的无配额现状）。
- `stem` 参数未做字符白名单（既有 DOCX 导出同样如此）；调用方为本机受信 UI。

## 结论

无新增高危问题；两项已知限制记录在案，不阻塞 RC17 验收。

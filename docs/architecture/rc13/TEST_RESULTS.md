# RC13 测试结果（TEST_RESULTS）

## 1. RC13 专项测试

命令：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_rc13_literature_engine.py tests/integration/test_rc13_literature_integration.py tests/integration/test_rc13_literature_e2e.py -q
```

原始结果（2026-11-30 复跑）：

```
........................                                                 [100%]
24 passed in 4.50s
```

| 测试文件 | 项数 | 说明 |
| --- | --- | --- |
| `tests/unit/test_rc13_literature_engine.py` | 12 passed | 检索引擎、DOI 查询、去重、评分、检索历史、笔记增删改查 |
| `tests/integration/test_rc13_literature_integration.py` | 9 passed | 真实 Sidecar dispatch + 真实 SQLite 落库 |
| `tests/integration/test_rc13_literature_e2e.py` | 3 passed | 真实 HTTP 分发、真实 PDF 上传解析、证据图集成 |

## 2. 全量回归

命令：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -q
.\.venv\Scripts\python.exe -m pytest tests/integration -q
```

原始结果（2026-11-30）：

```
tests/unit        → 531 passed, 1 skipped, 3 warnings in 133.87s
tests/integration → 278 passed, 4 skipped, 55 warnings in 185.48s
```

与 RC12 基线对比：

| 范围 | RC12 基线 | RC13 后 | 变化 |
| --- | --- | --- | --- |
| 单元测试 | 480 passed, 1 skipped | 531 passed, 1 skipped | +51（含 RC13 12 项） |
| 集成测试 | 250 passed, 4 skipped | 278 passed, 4 skipped | +28（含 RC13 12 项） |

**无回归**：RC1–RC12 既有测试全部保持通过。

## 3. 测试设计说明

- 全部使用真实数据库操作（真实 Store、真实 SQLite、真实 sidecar 子进程、真实 HTTP），无静态 JSON 冒充。
- E2E 使用 `reportlab` 生成真实 PDF、`PIL` 生成扫描件，验证真实解析与扫描检测。
- 真实文献 API（Crossref/OpenAlex/Semantic Scholar/arXiv）网络偶发失败属网络问题，单独标注，不混入通过率。
- 真实模型阅读：当前无可用模型凭据，确定性阅读路径已验证，模型阅读路径标记 **NOT VERIFIED**（代码已实现，未做真实调用）。

## 4. 前端编译

- Web `tsc`：RC13 相关文件零错误；`Models.tsx` 存在 3 个**既有** TS 错误（RC12 前已存在，属范围外，未动）。

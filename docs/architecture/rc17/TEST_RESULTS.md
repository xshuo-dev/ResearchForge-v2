# RC17 测试结果（TEST_RESULTS）

## 专项测试

| 测试文件 | 类型 | 结果 |
| --- | --- | --- |
| `tests/unit/test_rc17_writing_engine.py` | 单元（真实 SQLite + 真实 reportlab；模型传输在服务边界打桩） | **11 passed** |
| `tests/integration/test_rc17_writing_engine_integration.py` | 集成（真实 sidecar HTTP + 真实 SQLite + 真实 PDF 字节） | **6 passed** |
| 合计 | | **17 passed** |

## 全量回归

| 套件 | 结果 |
| --- | --- |
| `tests/unit` | **602 passed, 1 skipped**（RC16 为 591+1，新增 11） |
| `tests/integration` | **298 passed, 4 skipped, 0 failed**（RC16 为 291+1 failed+4 skipped；修复 1 项失败并新增 6） |

## 本轮同时修复的既有缺陷

| 缺陷 | 根因 | 验证 |
| --- | --- | --- |
| `GET /v1/projects/{id}/artifacts` 返回 500 | `_dispatch` 内 RC16 路由局部变量 `artifacts` 遮蔽模块导入 `runtime.harness.artifacts` → `UnboundLocalError` | 手工复现 200；`test_recovery_and_stream.py` 5/5 |
| RC16 集成测试硬编码 `schema_version == 28` | v29 前向兼容 | 改为 `>= 28`，v28 三表断言保留 |

## 测试覆盖点（RC17）

- v29 迁移建表、幂等重复迁移
- 大纲调用写入 `writing_runs`（kind/model/tokens/output hash）
- 预览（save=False）不触碰章节与版本
- 保存（save=True）追加旧/新版本并递增版本号
- 二次保存保留完整历史（版本序列 `0,1,1,2`）
- 恢复旧版本为追加式新版本，历史不删除
- 恢复时拒绝跨章节版本
- PDF 导出真实 `%PDF` 字节、sha256 一致、磁盘哈希一致
- 不支持的导出格式被拒绝
- HTTP 层：版本/写作历史初始为空、PDF/DOCX 导出、非法格式 400、未知版本非 200

## 未覆盖 / 未验证

- **真实模型写作调用**：本机无可用 DeepSeek 凭据，未做真实生成；单元测试在服务边界
  打桩并明确标注，不计入真实模型验证。标记 **NOT VERIFIED**。
- **前端面板**：本轮仅补契约层（types/client），未实现 UI。标记 **NOT VERIFIED**。
- 集成套件中 `test_literature_search_and_verify_hit_the_real_api` 等真实网络用例
  依赖外网，本轮结果中 4 项 skipped 属既有网络受限跳过，不计入通过率。

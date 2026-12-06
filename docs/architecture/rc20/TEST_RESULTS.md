# RC20 Test Results

环境：`.\.venv\Scripts\python.exe`，Windows，2026-12-01。

## 专项

```
pytest tests/unit/test_rc20_research_loop.py -q
......  [100%]
6 passed in 2.56s

pytest tests/integration/test_rc20_research_loop_integration.py -q
...  [100%]
3 passed in 2.90s
```

覆盖：

- v32 迁移与幂等；
- 全链路 8 步 completed；
- DOCX 真实文件存在、非空、带 sha256；
- 缺失输入 → partial + blocked 原因；
- 断点恢复只重跑未完成步骤；
- 未知项目 / 非法格式拒绝；
- 运行历史列表与详情；
- HTTP 端到端（真实 sidecar + 真实 SQLite）。

## 修复记录

集成测试最初误用 `rf.db`，而 sidecar 实际数据库为 `researchforge.db`，导致种子数据写入空库。已修正 RC19/RC20 集成测试的数据库路径，并在真实库上重跑通过。

## 未验证

- 真实模型写作/审稿：无凭据，NOT VERIFIED。
- 外部文献 API 自动检索：网络受限，NOT VERIFIED。
- 闭环 UI 面板：NOT VERIFIED。


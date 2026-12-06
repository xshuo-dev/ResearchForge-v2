# RC12–RC20 Test Report

## 本次执行

```
.\.venv\Scripts\python.exe -m pytest tests/unit -q
628 passed, 1 skipped, 3 warnings in 172.92s

.\.venv\Scripts\python.exe -m pytest tests/integration -q
309 passed, 4 skipped, 56 warnings in 215.47s
```

## 分阶段专项

| 阶段 | 单元 | 集成 |
| --- | --- | --- |
| RC17 | 11 | 6 |
| RC18 | 11 | 4 |
| RC19 | 9 | 4 |
| RC20 | 6 | 3 |

## 覆盖要点

- 迁移幂等与旧数据可读。
- 真实 SQLite 写入/读回。
- 真实 sidecar 子进程 + HTTP + token。
- 并发执行、重试、失败隔离。
- 真实 DOCX 文件生成与哈希。
- 未知实体/非法关系/未验证状态拒绝。

## 已知非功能问题

- 全量集成首次运行偶发 2 项临时目录竞态失败；单独与二次全量通过。
- 后台 DAG 线程在测试清理阶段可能输出 `unable to open database file` 警告，不影响断言结果。
- Web 端 `Models.tsx` 既有 3 个类型错误，未在本阶段修复。

## 未验证

- 真实模型调用（DeepSeek 凭据缺失）。
- 外部文献 API（网络限制）。
- 前端面板（仅客户端方法）。


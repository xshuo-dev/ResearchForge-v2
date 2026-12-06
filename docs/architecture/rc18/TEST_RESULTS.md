# RC18 Test Results

执行环境：`.\.venv\Scripts\python.exe`，Windows，2026-12-01。

## 专项测试

```
pytest tests/unit/test_rc18_quality_gate.py tests/integration/test_rc18_quality_gate_integration.py -q
...............  [100%]
15 passed in 5.15s
```

- 单元：11 passed
- 集成：4 passed（真实 sidecar 子进程 + HTTP + 临时 SQLite）

## 相关回归

```
pytest tests/unit/test_rc17_writing_engine.py tests/unit/test_rc18_quality_gate.py -q
......................  [100%]
22 passed in 8.88s
```

## 全量回归

```
pytest tests/unit -q
613 passed, 1 skipped, 3 warnings in 164.10s

pytest tests/integration -q
302 passed, 4 skipped, 56 warnings in 214.01s
```

## 修复记录

1. 同一稿件重复运行门禁时 `run_id` 内容哈希碰撞 → 增加 UUID 后缀，保持追加语义。
2. RC17 迁移测试硬编码 `29` → 改为 `>= 29` 与 `== SCHEMA_VERSION`。

## 未验证

- 真实模型写作 + 门禁联动：本机无可用 DeepSeek 凭据，NOT VERIFIED。
- 前端质量门禁面板：NOT VERIFIED（仅提供 HTTP 客户端方法）。


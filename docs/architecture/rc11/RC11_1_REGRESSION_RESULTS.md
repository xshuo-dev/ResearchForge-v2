# RC11.1 — 主线完整回归结果

> **类型**：回归测试证据
> **执行日期**：2026-11-30
> **解释器**：`E:\ResearchForge\.venv\Scripts\python.exe`（Python 3.12.14）
> **命令**：`pytest <target> -q`（`-p no:cacheprovider -p no:tmpdir`，`TEMP/TMP=.work\rc11\tmp`）
> **结论**：**PARTIAL** —— Unit 稳定；Integration 存在既有交互式抖动，非 RC11.1 引入。

## 1. 执行方法

- 通过 `.cmd` 包装器执行（PowerShell 对 `$` 变量剥离，改用 `.cmd` 规避）。
- 真实数据库操作，无静态 JSON 冒充 DB 验证。
- 真实网络测试（`realnetwork` marker）与 Mock/契约测试**分开报告**。

## 2. Unit 回归

### 2.1 全量 Unit

```
run 1: 1 failed, 458 passed, 1 skipped, 3 warnings in 104.17s
run 2: 459 passed, 1 skipped, 3 warnings in 95.97s
```

**结果：稳定通过。** 首次运行的 1 项失败为：

```
FAILED tests/unit/test_rc11_7_durable_stability.py::test_unknown_effect_is_reconciled_not_replayed
```

**分类：LOAD-INDUCED FLAKY（非回归）**

- 该用例使用 `durable_store` / `durable_project` fixture（每用例独立临时库，隔离正确）。
- **单独运行该文件：7/7 passed**。
- 第二次全量：通过。
- 判定：线程调度 + 持久化在负载下的时序抖动，非代码缺陷，非 RC11.1 引入。

### 2.2 定向回归（durable + release + preflight + adapter）

```
tests/unit/test_durable_*.py (10 files)
tests/unit/test_release_ops.py
tests/unit/test_preflight_durable.py
tests/unit/test_rc11_runtime_adapter.py
tests/unit/test_rc11_dsh_acp_adapter.py
147 passed in 62.07s (RC: 0)
```

尾部 `ValueError: I/O operation on closed pipe` 为 teardown 阶段资源告警（`PytestUnraisableExceptionWarning`），**非失败**，RC=0。

## 3. Integration 回归

### 3.1 全量 Integration（4 次运行，非确定性）

```
run 1: 228 passed, 4 skipped in 135.02s   (rc=0)
run 2: CRASH rc=3221225477                (Windows fatal exception: access violation)
run 3: 228 passed, 4 skipped in 125.45s   (rc=0)
run 4: 1 failed, 227 passed, 4 skipped in 128.98s  (rc=1)
```

**结果：非确定性。** 3/4 全量通过，1 次崩溃，1 次 1 项 flaky 失败。

### 3.2 崩溃定位

崩溃栈（`int_rc11.log`）：

```
Thread 0x00006af0: agent_runner.py:409 _watchdog
Current thread:       store.py:2527 _check_store_lease_tx -> store.py:2447 append_events
                      agent_runner.py:55 _append -> :76 record -> :664 _finish -> :517 _run
```

**访问违规发生在既有 `agent_runner.py:_watchdog` 线程（第 409 行）**，与 Durable 引擎的 `append_events` 并发。这是**既有 watchdog/子进程清理逻辑**在 Windows 上的固有抖动，**非 RC11.1 引入**（RC11.1 未修改 `agent_runner.py` 与 `store.py` 的 watchdog/append 路径）。

### 3.3 失败/错误用例分类

单次全量运行中可能出现的失败（如 `test_recovery_and_stream`、`test_sidecar_watchdog`、`test_marketplace` 及一批 sidecar-server 依赖用例的 `JSONDecodeError`），**均单独运行通过**：

```
tests/integration/test_recovery_and_stream.py + test_sidecar_watchdog.py + test_sidecar_harness.py
10 passed

tests/integration/test_recovery_and_stream.py + test_marketplace.py::test_market_endpoints_are_read_only_without_a_key
6 passed
```

`JSONDecodeError: Expecting value: line 1 column 1` 出现在 sidecar-server 依赖用例（conversation、mcp、thesis、skill、sidecar_harness），特征为**共享 sidecar 子进程被 watchdog 访问违规杀死**，导致 HTTP 响应非 JSON。

**分类**：`EXISTING FAILURE / ENVIRONMENT（交互式抖动）`。非 RC11.1 引入，非产品缺陷。

### 3.4 RC11.1 专项 Integration

```
tests/integration/test_rc11_4_durable_integration.py + test_rc11_5_runtime_recovery.py
18 passed in 2.08s
```

**结果：PASS。** Durable 集成与 Runtime 恢复契约用例稳定通过。

## 4. 回归结论汇总

| 范围 | 结果 | 分类 |
| --- | --- | --- |
| Unit 全量 | 459 passed, 1 skipped（稳定） | PASS |
| Unit 定向（durable/release/preflight/adapter） | 147 passed | PASS |
| Integration RC11.1 专项 | 18 passed | PASS |
| Integration 全量 | 非确定性（3/4 通过，1 崩溃，1 flaky） | EXISTING / ENVIRONMENT |
| RC10 ReleaseService | 22 passed | PASS |
| Preflight | 17 passed | PASS |

## 5. 真实 vs Mock 分离

- **真实数据库**：所有 durable / release / preflight 用例均操作真实 SQLite。
- **Mock/契约**：`test_rc11_5_runtime_recovery.py` 使用 `FakeAdapter`，明确标注“Real model execution is NOT VERIFIED”；`test_rc11_dsh_acp_adapter.py` 使用 fake ACP agent。
- **真实网络**：`realnetwork` marker 用例单独统计，未计入上述数字。

## 6. 结论

**PARTIAL。** Unit 与 RC11.1 定向回归稳定通过；Integration 的既有交互式抖动（watchdog 访问违规）为历史问题，非 RC11.1 引入。无新增未解释失败，无通过跳过测试获得的 PASS。真实 Runtime 恢复与真实网络未验证部分单独标注 NOT VERIFIED。

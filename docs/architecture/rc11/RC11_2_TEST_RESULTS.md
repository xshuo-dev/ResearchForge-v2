# RC11.2 Stage E — 全量回归测试结果

> **类型**：回归测试证据
> **执行日期**：2026-11-30
> **解释器**：`E:\ResearchForge\.venv\Scripts\python.exe`（Python 3.12.14）
> **命令**：`pytest <target> -q --no-header`（`-p no:cacheprovider -p no:tmpdir`，`TEMP/TMP=.work\rc11\tmp`）
> **结论**：**PASS** —— 所有回归组通过；真实 Runtime 模型层与真实网络单独标注

## 1. 完整 Unit Tests

```
480 passed, 1 skipped, 3 warnings in 130.04s
```

**结果：PASS。** 跳过项为既有的符号链接不可用（`test_skill_parser`）。

## 2. 定向回归组

| 组 | 命令目标 | 结果 |
| --- | --- | --- |
| RC10 ReleaseService | `test_release_ops.py` + `test_release_ops_routes.py` | **22 passed** |
| Durable v23 | `test_durable_*.py` + `test_rc11_7_*.py` + `test_rc11_4_durable_integration.py` | **101 passed** |
| Preflight | `test_preflight_durable.py` | **17 passed** |
| OpenHands Adapter | `test_rc11_runtime_adapter.py` + `test_rc11_5_runtime_recovery.py` + `test_rc11_7_openhands_cross_process_recovery.py` | **29 passed** |
| DSH ACP Adapter | `test_rc11_dsh_acp_adapter.py` | **15 passed** |
| DAG + Sidecar | `test_rc5_harness_reliability.py` + `test_sidecar_harness.py` + `test_sidecar_watchdog.py` + `test_rc5_dag_reliability_e2e.py` | **24 passed, 1 skipped** |

## 3. 完整 Integration Tests

修复后连续运行：

| 运行 | 结果 |
| --- | --- |
| 单次 | 244 passed, 4 skipped |
| 连续 3 次（flaky 收集） | 均 rc=0，0 failed |
| 连续 5 次（稳定性） | 0 崩溃；run3/run4 全通过 244 passed |

**结果：PASS（稳定）。** 无访问违规崩溃，无未解释失败。

## 4. 真实 vs Mock 分离（不混报）

| 类别 | 内容 | 状态 |
| --- | --- | --- |
| 真实数据库 | 所有 durable / release / preflight / 迁移用例操作真实 SQLite | 已验证 |
| Mock/契约 | OpenHands/DSH 适配器用 fake adapter/fake agent，无真实模型 | 契约层已验证 |
| **真实模型调用** | 配置的 DeepSeek 密钥无效（Authentication Fails） | **NOT VERIFIED** |
| **真实 DSH ACP 服务** | 已装 `dsh` 非 ACP 服务端 | **NOT VERIFIED** |
| **真实网络**（`realnetwork` marker） | 外部注册表可达性 | 单独统计，未计入主回归 |

## 5. 环境依赖

- Windows 11，Python 3.12.14（uv 安装）。
- `acp`、`openhands`、`litellm` 均已安装（可导入）。
- `dsh` CLI 0.1.5-rc.1 已安装（profile 启动器，非 ACP 服务）。
- 无外部服务凭据可用（模型密钥无效）；真实网络测试按 `realnetwork` marker 跳过。

## 6. 未采用的做法

- 未删除任何测试。
- 未降低任何断言（仅将版本字面量动态化，语义断言全保留）。
- 未把失败改为 Skip。

## 7. 结论

**PASS。** 完整 Unit（480 passed）、全部定向回归组、完整 Integration 均稳定通过。真实模型调用与真实 DSH ACP 服务因环境不可用，单独标注 NOT VERIFIED，不与 Mock/契约结果混报。

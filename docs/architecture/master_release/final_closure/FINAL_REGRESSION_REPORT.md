# RC21-F6 — 最终全量回归报告

日期：2026-12-01
解释器：`E:\ResearchForge\.venv\Scripts\python.exe`
结论：**PASS（本地确定性测试）**；真实 Crossref **BLOCKED（SSL 不可达）**

---

## 1. 全量 Python 测试

```powershell
.venv\Scripts\python.exe -m pytest tests/unit tests/integration -q -m "not realnetwork"
# 963 passed, 5 skipped, 4 deselected, 5 warnings in 441.09s (0:07:21)
```

原始日志：`.work/final_regression.log`。

- 5 个 skip 为环境门控（实时 provider / 平台），逐项由各自 suite 报告；
- 4 个 deselected 即 `realnetwork` 组，单独执行（见第 4 节）；
- 本轮 963 比上一轮 958 多 5 项：新增 Python 边界测试 1 项，以及本轮之前新增/调整的用例；
- 5 个 warning：pydantic TypedDict ReadOnly 提示与后台线程关闭提示，均不导致失败，未屏蔽。

耗时从 278 s 增至 441 s，原因是同时段存在 Rust release 构建与桌面应用运行；无失败、
无超时导致的用例错误。

## 2. 分片复跑

| 范围 | 命令要点 | 结果 |
|---|---|---|
| RC21 专项（4 文件） | evidence_graph_api / rbac / python_boundary / migration_v33 | **30 passed in 14.85s** |
| RC12–RC20 | `-k "rc12 or … or rc20"` | **195 passed, 1222 deselected in 62.36s** |
| Durable / Recovery / Release | 17 个 durable/recovery/release 文件 | **150 passed in 24.54s** |

## 3. 前端与 Rust

| 检查 | 结果 |
|---|---|
| `apps/web` `tsc --noEmit` | exit 0，无输出 |
| `apps/web` build | `build ok: dist/app.js 7,929,111 bytes, dist/app.css 150,852 bytes` |
| `apps/desktop` `tsc --noEmit` | exit 0，无输出 |
| `apps/desktop` build | `build ok: dist/app.js 7,689,223 bytes, dist/app.css 150,852 bytes` |
| `cargo check` | `Finished dev profile in 59.10s`，exit 0 |
| `cargo test` | **9 passed, 0 failed** |
| `tauri build`（release） | `Finished release profile in 3m 18s`；exe + NSIS 生成；MSI BLOCKED |

## 4. 真实网络

```powershell
.venv\Scripts\python.exe -m pytest tests/integration/test_literature_verification_integration.py -q -m realnetwork -rs
# 3 skipped, 10 deselected in 1.26s
# SKIPPED: BLOCKED: Crossref unreachable
```

直接探测：

```
Crossref  https://api.crossref.org/works/10.1038/nature12373
          ERROR: The SSL connection could not be established
OpenAlex  https://api.openalex.org/works/https://doi.org/10.1038/nature12373
          HTTP 200, 28,219 bytes
```

结论：本轮 Crossref **NOT VERIFIED（BLOCKED：网络）**；OpenAlex 真实可用。此前同一
会话早前记录的 Crossref 200 属于历史证据，不作为本轮通过依据。

## 5. 产物与哈希（SHA-256）

| 产物 | 大小 | SHA-256 |
|---|---|---|
| `target\release\researchforge-desktop.exe` | 5,105,664 | `4CEF691DD6EA5858D2A7D9E71788F736F56701B15C61726FCD8B957F099FE18E` |
| `bundle\nsis\ResearchForge_0.1.2-rc1_x64-setup.exe` | 2,457,476 | `D7799ADF2DB51D64311CFC7BEEBFFA79DF50E9D81ECC4556351717FB9499CBBE` |
| `apps\web\dist\app.js` | 7,929,111 | `B79D84134F07B0B4DF63561900AB117D3D405873CA2339223A86295CC59F924D` |

## 6. Flaky 处理

- 本轮未观察到 flaky；同一批 RC21 测试先后运行 3 次（29 → 30 → 30）结果稳定；
- 全量仅运行 1 次，未出现随机失败；
- 无测试被删除、跳过或放宽断言。

## 7. 未覆盖

| 项 | 状态 |
|---|---|
| 真实付费模型调用 | NOT VERIFIED（见 `MODEL_CALL_VERIFICATION.md`） |
| Crossref 真实请求 | BLOCKED（SSL） |
| Semantic Scholar / arXiv | NOT VERIFIED（本轮未执行） |
| MSI 打包 | BLOCKED（WiX 下载） |
| NSIS 安装器静默安装 | FAIL（exit 2，环境） |
| 视觉回归 / 无障碍 | NOT VERIFIED（无此套件） |

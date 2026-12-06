# RC21-F1 — 桌面安装与启动报告

日期：2026-12-01
结论：**便携启动 PASS；NSIS 静默安装 FAIL（exit 2，环境限制）；MSI 未生成（BLOCKED）**

---

## 1. 安装包

| 包 | 路径 | 大小 | SHA-256（前 16 位） |
|---|---|---|---|
| NSIS 安装器 | `apps\desktop\src-tauri\target\release\bundle\nsis\ResearchForge_0.1.2-rc1_x64-setup.exe` | 2,457,476 bytes | 见 `FINAL_REGRESSION_REPORT.md` 产物清单 |
| MSI | — | — | 未生成（WiX 下载失败） |

## 2. 静默安装尝试（真实结果）

```powershell
& ResearchForge_0.1.2-rc1_x64-setup.exe /S "/D=E:\ResearchForge\.work\installed_rf_rc21"
#   exit=2，目标目录为空

cmd /c "ResearchForge_0.1.2-rc1_x64-setup.exe /S /D=E:\ResearchForge\.work\installed_rf_rc21"
#   exit=2

Start-Process ... -ArgumentList '/S'   # 默认目录
#   exit code=2；%LOCALAPPDATA%\ResearchForge 下只有历史 probe.txt，无安装产物
```

NSIS 退出码 2 表示安装被中止。本机为非交互执行会话且对 `%LOCALAPPDATA%` 写入受限，
未能取得安装器内部日志。**未把安装器解包或伪造安装结果**。

## 3. 便携启动验证（真实运行证据）

在可写隔离环境中启动 release 二进制：

```powershell
$env:RF_STATE_DIR='E:\ResearchForge\.work\desktop_state'
$env:RF_WEBVIEW_DATA_DIR='E:\ResearchForge\.work\webview2_data'
$env:WEBVIEW2_USER_DATA_FOLDER='E:\ResearchForge\.work\webview2_data'
$env:TMP='E:\ResearchForge\.work\tmp'; $env:TEMP=$env:TMP
Start-Process apps\desktop\src-tauri\target\release\researchforge-desktop.exe
```

| 检查项 | 实测结果 |
|---|---|
| 进程存活 | `pid 45988`，`Responding=True`，持续 > 60 s |
| 窗口 | `MainWindowTitle = "ResearchForge · 科研工作台"`，`MainWindowHandle = 2624710` |
| Sidecar 派生 | 子进程 `python.exe -m runtime.sidecar --workspaces \\?\E:\ResearchForge\workspaces`（pid 43836，父 45988） |
| Sidecar ready | `readyMs=964`，`port=53604`，`source=repository`，`pythonVersion=3.12.14` |
| 端口 | `127.0.0.1:53604 LISTENING`（pid 13844，sidecar 子进程） |
| 鉴权 | `GET /v1/health` 无 token → **401 Unauthorized** |
| 前端通信 | 端口上存在多条 `TIME_WAIT` 连接，证明 WebView 前端在持续轮询真实 API |
| 文件访问 | `E:\ResearchForge\workspaces` 存在且包含项目目录；sidecar 以其为根 |
| 状态持久化 | `audit.jsonl`、`researchforge.db`、`researchforge.db-wal` 均真实写入 |

`audit.jsonl` 关键两行（原文）：

```json
{"action":"runtime_resolved","detail":{"packaged":false,"pythonPath":"E:\\ResearchForge\\.venv\\Scripts\\python.exe","source":"repository","repo":"E:\\ResearchForge"}}
{"action":"sidecar_start","detail":{"endpoint":"http://127.0.0.1:53604","pid":43836,"port":53604,"readyMs":964}}
```

## 4. 退出与崩溃清理

| 场景 | 结果 |
|---|---|
| `CloseMainWindow()` | 返回 True，窗口关闭；应用进程保留（托盘行为，属既有设计） |
| 强制结束应用（模拟崩溃） | 12 秒内 sidecar `43836`、子进程 `13844` 全部退出，端口释放 |

说明 sidecar 的 `--parent-pid` 看门狗生效，崩溃不会留下孤儿 Python 进程。

## 5. 重启验证

同一二进制先后启动两次：第一次在默认 AppData（受宿主写入限制）进入 degraded 存储模式但
窗口正常；第二次使用可写隔离目录后 sidecar 完整启动。两次均无崩溃、无残留进程。

## 6. 结论与边界

- 桌面应用本体：**PASS**（窗口、sidecar、鉴权、持久化、崩溃清理均有实测证据）。
- NSIS 安装器生成：**PASS**；静默安装执行：**FAIL（环境）**。
- MSI：**BLOCKED**（WiX 下载）。
- 安装包在普通用户交互式桌面上的完整安装流程，需在非受限会话中复验；本报告不声称已验证。

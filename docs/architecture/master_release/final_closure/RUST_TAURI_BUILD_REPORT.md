# RC21-F1 — Rust / Tauri 构建报告

日期：2026-12-01
仓库：`E:\ResearchForge`（HEAD `ca595a5e…`，分支 `fix/thesis-workspace-delivery-rc1`）
结论：**PASS（构建与运行）**；MSI 打包 **BLOCKED（WiX 下载网络失败）**，NSIS 安装包 **PASS**

---

## 1. 环境核验

| 项 | 结果 |
|---|---|
| Rust | `rustc 1.100.0 (0ef1bc386 2026-11-09)`，`cargo 1.100.0` |
| 工具链来源 | `E:\ResearchForge\.tools\cargo\bin`（rustup stable-x86_64-pc-windows-msvc，历史已安装，未修改用户 PATH） |
| MSVC | Visual Studio 2022 Community，MSVC 14.43.34808（`link.exe` 可用） |
| Windows SDK | 存在（`C:\Program Files (x86)\Windows Kits\10\bin`） |
| WebView2 Runtime | 158.0.4370.45 |
| Node / npm | v24.15.0 / 11.12.1 |
| Tauri CLI | `node_modules\.bin\tauri`（`@tauri-apps/cli ^2.12.6`） |

本次未安装新工具链；`.tools/rustup/rustup-init.exe` 为备用下载，未执行安装（已有可用工具链）。

## 2. 构建过程中修复的两个环境问题

### 2.1 `link.exe` 无法写系统 Temp（LNK1104）

首次 `cargo check` 失败：

```
LINK : fatal error LNK1104: 无法打开文件"C:\Users\<user>\AppData\Local\Temp\lnk{...}.tmp"
```

根因：宿主环境限制进程写入 `%LOCALAPPDATA%\Temp`。将 `TMP`/`TEMP` 指向工作区内
`E:\ResearchForge\.work\tmp` 后，同一命令通过。**未修改任何项目配置**。

### 2.2 WebView2 用户数据目录被占用（0x800700AA）

首次启动 release exe 崩溃（`0xC0000409`）。panic hook 落盘的日志给出根因：

```
Failed to setup app: ... failed to create webview: WebView2 error:
WindowsError(Error { code: HRESULT(0x800700AA), message: "请求的资源在使用中。" })
```

通过 `WEBVIEW2_USER_DATA_FOLDER`（或项目支持的 `RF_WEBVIEW_DATA_DIR`）指向独立目录后，
窗口正常创建。这是本机多 WebView2 应用共用默认目录导致的资源冲突，不是产品缺陷。

## 3. 构建结果（真实命令与退出码）

```powershell
$env:TMP='E:\ResearchForge\.work\tmp'; $env:TEMP=$env:TMP
$env:PATH='E:\ResearchForge\.tools\cargo\bin;'+$env:PATH

cargo check --manifest-path apps/desktop/src-tauri/Cargo.toml
#   Finished `dev` profile [unoptimized + debuginfo] target(s) in 59.10s   exit=0

cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml
#   test result: ok. 9 passed; 0 failed; 0 ignored                        exit=0

node apps/desktop/scripts/build.mjs
#   build ok: dist/app.js 7,689,223 bytes, dist/app.css 150,852 bytes     exit=0

node_modules\.bin\tauri build
#   Finished `release` profile [optimized] target(s) in 3m 18s
#   Built application at: apps\desktop\src-tauri\target\release\researchforge-desktop.exe
#   bundle\nsis\ResearchForge_0.1.2-rc1_x64-setup.exe  (exit=1，仅 MSI 阶段失败)
```

| 产物 | 大小 | 状态 |
|---|---|---|
| `target\release\researchforge-desktop.exe` | 5,105,664 bytes | PASS |
| `bundle\nsis\ResearchForge_0.1.2-rc1_x64-setup.exe` | 2,457,476 bytes | PASS |
| MSI | — | **BLOCKED**：`Downloading wix314-binaries.zip` 超时；手动重试 GitHub 下载 SSL 失败 |

`target/debug/researchforge-desktop.exe`（15,566,848 bytes）用于捕获 panic 信息，
`--selftest` 通过：

```
$ researchforge-desktop.exe --selftest E:\ResearchForge
{ "root": "E:\\ResearchForge", "runs": [] }   exit=0
```

## 4. 未修改项

- 未改 `Cargo.toml`、`tauri.conf.json`、`Cargo.lock`；
- 未升级/降级任何依赖；
- 未修改用户 PATH 或系统环境；
- 未删除既有 `.tools` 工具链。

## 5. 结论

Rust 工具链、`cargo check`、Rust 单元测试、release 编译、NSIS 安装包生成均为真实
执行并通过。MSI 因外部下载失败未生成，记录为 BLOCKED，不影响 NSIS 安装包可用性。

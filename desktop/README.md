# ResearchForge Desktop v0.1 (P0-C)

Tauri 2 + React 18 + TypeScript 桌面工作台。本阶段只做**只读的历史事件回放**：读取 P0-B
真实执行时写入的 `workspaces/<run>/execution.log`（契约 `rf.task.event.v1`）与科研产物，
不启动任何模型、不执行任何 Agent 工具进程。界面在每个视图顶部显式标注“历史事件回放”，
不冒充实时执行。

```
desktop/
├─ src/                     React 前端（TS，严格模式）
│  ├─ App.tsx               编排：bootstrap → 打开 run → 记录历史
│  ├─ lib/api.ts            唯一 IPC 出口（全部 invoke，无 HTTP、无 fetch）
│  ├─ lib/types.ts          与 Rust 端 serde 结构一一对应的类型
│  ├─ lib/format.ts         字节/时间/事件配色
│  └─ components/           Sidebar / RunView / Conversation / Timeline /
│                           ToolCalls / RawLog / Inspector / PreviewOverlay / Markdown
├─ src-tauri/               Rust 后端（Tauri 2）
│  ├─ src/workspace.rs      路径沙箱 + execution.log 解析 + 预览整形（含单测）
│  ├─ src/store.rs          history.json / config.json / audit.jsonl（含单测）
│  └─ src/lib.rs            11 个 #[tauri::command] + 窗口构建 + --selftest
└─ scripts/                 构建与证据采集（rollup 构建、CDP 截图、图标生成）
```

## 构建（本机已验证的路径）

本仓库的开发机处于受限环境，常规 `npm create tauri-app` / `vite` / `@tauri-apps/cli`
路径不可用，构建链是**显式两步**：

```powershell
# 0) 载入本地工具链环境（rustup/cargo 装在仓库内 .tools/，不写用户 profile）
. .\desktop\scripts\dev-env.ps1

# 1) 前端（Rollup，进程内，无子进程依赖）
cd desktop
npm install --no-audit --no-fund --ignore-scripts --cache "$env:CARGO_HOME\..\npm-cache"
node scripts\build.mjs          # -> dist/app.js, dist/app.css, dist/index.html
npx tsc --noEmit                # 类型检查（0 错误）

# 2) 桌面二进制（等价于 tauri build，仅省去 CLI 包装）
cd src-tauri
cargo build --release           # -> target/release/researchforge-desktop.exe
```

前端必须先于 Rust 构建：`tauri.conf.json` 的 `frontendDist` 指向 `../dist`，资源在
**编译期**嵌入二进制。

### 为什么不用 vite / @tauri-apps/cli

- `esbuild`（vite 与 tauri CLI 的前端步骤都依赖它）需要 `child_process.spawn` 一个
  服务进程；本机策略禁止 Node 创建子进程（`spawn EPERM`）。`esbuild-wasm` 的 Node 分支
  同样 spawn，只有浏览器分支可用。
- `@tauri-apps/cli` 自身要 spawn `cargo`，同样是 `EPERM`。
- 因此前端用 **Rollup**（纯进程内，原生 binding 是 `.node` 插件）打包，Rust 侧直接调用
  `cargo`（`cargo` 能正常创建 `rustc` 子进程）。

### 依赖下载的代理说明

`src-tauri/.cargo/config.toml` 把 crates.io 换成 `sparse+http://127.0.0.1:8899/index/`，
配合 `scripts/local_registry_proxy.py`（本机 HTTP → 上游 HTTPS）。原因：本机 Windows
SChannel 不可用，`cargo` 直接走 TLS 会报
`schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS`。**若在正常网络环境
下构建，删除该 `.cargo/config.toml` 即可使用官方 crates.io**，源码无需改动。

## 运行与验证

```powershell
# 数据来源：workspaces 根（也可在 UI 底部状态栏看到实际取值）
$env:RF_WORKSPACES_ROOT = "E:\ResearchForge\workspaces"
# 历史/审计存放位置（缺省为 %APPDATA%\com.researchforge.desktop）
$env:RF_STATE_DIR       = "E:\ResearchForge\.tools\desktop-state"
# WebView2 用户数据目录（缺省为 %LOCALAPPDATA%\<identifier>）
$env:RF_WEBVIEW_DATA_DIR = "E:\ResearchForge\.tools\webview2"

.\src-tauri\target\release\researchforge-desktop.exe

# 无窗口冒烟：跑通数据层并输出 JSON（可在 CI 中使用）
.\src-tauri\target\release\researchforge-desktop.exe --selftest E:\ResearchForge\workspaces
```

证据采集（真实点击真实 WebView2，通过 DevTools Protocol）：

```powershell
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = "--remote-debugging-port=9222"
# 另一个终端：
python desktop\scripts\capture-scenarios.py --port 9222 --outdir evidence\screenshots
python desktop\scripts\probe-history.py    --port 9222 --label restart-2
```

## 安全边界（本阶段已实现的部分）

- 前端没有任何 Shell/进程执行面：`src/lib/api.ts` 只调用 `invoke`，命令集合固定。
- 文件访问先过 `workspace::safe_rel` + `safe_join`（拒绝绝对路径、`..`、NUL，canonicalize
  后必须仍在 run 目录内），列表有深度/数量上限，预览有 256 KiB（文本）/ 8 MiB（图片）上限。
- 前后端只用 Tauri 的进程内 IPC，**不使用 loopback HTTP**，因此不存在 per-launch token
  的问题面（若未来引入 sidecar HTTP，必须实现 per-launch token 校验）。
- `request_stop` 只接受 `run_id`，且只从“活动任务登记表”查 PID；回放模式下没有登记，
  因此返回真实的拒绝原因，不伪造“已停止”。

## 已知限制

- 本阶段没有“启动真实任务”的入口（模型通道不可用），停止按钮等价的真实路径见
  `docs/P0_real_execution.md` §6 与 `runtime/supervisor`。
- WebView2 渲染需要正常完整性级别；在 DSH 的低完整性沙箱中 Chromium 的 mojo 通道创建
  会被系统拒绝（`0x8005`/`0x8000FFFF`），这是审计环境受限，不是应用缺陷。

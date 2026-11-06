# P0-C 验收报告 — ResearchForge Desktop v0.1

阶段：P0-C（Rust/Tauri 工具链 + 桌面工作台 + 安全与兼容）
基线 commit：`5746d52`（P0-A/P0-B 结束）
执行时间：2026-11-06 19:05 → 20:20（Asia/Shanghai）
项目名称、架构、既有代码：**未改动**（`runtime/`、`tests/`、`scripts/`、`docs/` 全部保留，本轮只新增 `desktop/`）

---

## 1. 总体判定

| 项目 | 判定 | 依据 |
|---|---|---|
| P0-C 任务一：Rust stable-msvc + Tauri 2 构建链 | **PASS**（附 2 个环境限制） | rustc/cargo 真实安装并可编译；Tauri 2.12.5 应用 release 构建成功，产出 3,243,008 B exe |
| P0-C 任务二：Desktop v0.1 工作台 | **PASS** | 窗口真实启动；10 张 CDP 截图来自真实 WebView2 渲染；预读真实科研产物 |
| P0-C 任务三：安全与兼容 | **PASS**（1 项仍开放） | 无 Shell 执行面、路径限制、IPC 无 loopback HTTP、停止不伪造；专有依赖许可**仍未解决** |
| P0-C 任务四：Token 记录 | **PASS** | 本文 §6 记录真实模型用量与本会话 harness 用量 |
| 阶段门（Gate 1：桌面壳可运行） | **CONDITIONAL PASS** | 应用功能 PASS；但“模型驱动真实任务”仍因 BLOCK-1 不可用 |
| 遗留：模型恢复后补跑 S3（RT-04 agent 驱动取消） | **BLOCKED** | 本轮复测仍 `403 AccessDenied.Unpurchased`，未重试 |

结论：**PASS**，含 1 个未解决的合规阻断项（D1 专有依赖）与 1 个未解除的外部阻断（BLOCK-1 模型配额）。

---

## 2. 任务一：工具链（真实版本与路径）

| 组件 | 版本 | 位置 |
|---|---|---|
| rustc | `1.99.1 (58cf8f9c3 2026-10-13)` | `E:\ResearchForge\.tools\rustup` + `.tools\cargo` |
| cargo | `1.99.1 (5f94df478 2026-08-27)` | 同上 |
| rustup default | `stable-x86_64-pc-windows-msvc`（target `x86_64-pc-windows-msvc`） | 同上 |
| Tauri | `tauri 2.12.5` / `tauri-build 2.7.4` / `tauri-codegen 2.7.4` / `tauri-macros 2.7.4` | `desktop/src-tauri/Cargo.lock` |
| WebView2 Runtime | `156.0.4314.58`（P0-A 已记录） | 系统 |
| Node / npm | `v24.15.0` / `11.12.1` | 系统 |

安装方式与合规性：
- 工具链装在**仓库内** `.tools/`（`release/downloads`、`registry-cache` 同在此处），
  **不写用户 profile、不改系统环境变量、不装系统服务**；删除 `.tools/` 即完全卸载。
- `--no-modify-path` 明确关闭 PATH 修改；所有构建命令通过 `desktop/scripts/dev-env.ps1`
  临时注入 `RUSTUP_HOME`/`CARGO_HOME`。
- 官方 CDN 在本网络下 `rust-std` 下载停滞（25 分钟 0 字节 `.partial`，已终止）；改用
  `rsproxy.cn` 镜像 4 分钟内完成。**这是网络环境事实，不是配置缺陷。**

Tauri CLI（`@tauri-apps/cli`）**未使用**：它需要 `spawn` cargo，在本机策略下 `EPERM`。
改为直接 `cargo build --release`，产物与 CLI 等价（`tauri-build` 生成资源、`tauri-codegen`
嵌入 `frontendDist`）。已在 `desktop/README.md` 写明在正常环境可直接换回 `cargo tauri build`。

构建错误与处理（全部真实）：

| # | 错误 | 处理 |
|---|---|---|
| 1 | `schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS` | 自建 `scripts/local_registry_proxy.py`（本机 HTTP → 上游 HTTPS）+ `.cargo/config.toml`；不改全局配置 |
| 2 | `package.metadata does not exist` + `icons/icon.ico not found` | 补 `[package.metadata]`；`scripts/make_icon.py` 生成 7 尺寸 ico |
| 3 | `E0277: PathBuf doesn't implement Display` | `rel.to_string_lossy()` |
| 4 | `LNK1104: 无法打开 .tmp` | 把 `TEMP`/`TMP` 指向 `.tools/tmp` |
| 5 | 裸 `cargo build` 下窗口加载 `http://127.0.0.1:5173`（dev 判定） | 开启 `tauri` 的 `custom-protocol` feature |

---

## 3. 任务二：Desktop v0.1 交付内容

### 3.1 功能对照

| 验收要求 | 实现 | 证据 |
|---|---|---|
| 原创深色企业级布局 | 252px 侧栏 + 中央 + 344px 观察台三栏，CSS 变量设计系统（`--bg #0a0c0f`、单一薄荷强调 `#2dd4bf`），26 KB `styles.css` | `app-01-conversation.png` |
| 科研任务列表与会话区 | 侧栏“运行记录”列出 5 个真实 run（状态/事件数/字节/打开次数）；会话区渲染 task.input、agent.message、tool.*、artifact.*、approval.*、runtime.log | `app-01`、`app-10` |
| Agent 原始事件回放与执行轨迹 | “执行轨迹” tab：seq / type / raw_event_type / 时间，点击展开完整 JSON | `app-02-timeline.png` |
| 本地科研项目文件树 | 观察台“科研文件”列 5 个真实产物（含字节数），点击即预览 | `app-01`、`app-10` |
| CSV / PNG / Markdown / Python 预览 | 表格式（含行数统计与截断提示）、图片 dataURL、Markdown 渲染、Python 语法着色 + 行号 | `app-05`…`app-08` |
| 工具调用记录与执行日志 | “工具调用” tab（按 `tool_call_id` 配对，显示耗时/退出码）、“原始日志” tab（逐行原始 JSON + 行号） | `app-03`、`app-04` |
| 任务状态与停止按钮 | 状态徽标取自最后一条 `task.*` 事件；停止按钮走 `request_stop`，回放模式返回真实拒绝原因 | `app-09-stop-refused.png` |
| 本地任务历史持久化 | `history.json`（最多 50 条、最近优先、同 run 累加 openCount）；重启后恢复 | `evidence/p0c_history_restore.json` |
| **必须标记“历史事件回放”** | 顶部胶囊“历史事件回放·非实时执行”、会话顶部黄色 banner、观察台“P0-C 回放模式”、CSP 无外联 | `app-01`、`app-10` |

### 3.2 读取的真实数据（全部来自 P0-B 实际运行）

`p0b-experiment`：31 条事件、10 类事件、24.7 KB 日志、34.5 s 时长、5 个产物
（`dataset.csv` 12.8 KB / `execution.log` 24.7 KB / `generate_analysis.py` 2.3 KB /
`report.md` 225 B / `result.png` 63.1 KB），任务 ID `task_b2796a16bf7c`，状态“已完成”。
另 4 个 run：`p0b-approval-approve`(16 事件)、`p0b-approval-reject`(11)、`p0b-cancel`(10)、
`p0b-smoke`(26)。

### 3.3 测试与静态检查（真实输出）

| 检查 | 命令 | 结果 |
|---|---|---|
| Rust 单元测试 | `cargo test --release` | **9 passed / 0 failed**（路径沙箱 5 项、存储 4 项） |
| TypeScript 类型检查 | `npx tsc --noEmit` | **0 错误** |
| 前端构建 | `node scripts/build.mjs` | `dist/app.js 201,827 B`、`dist/app.css 19,511 B` |
| 数据层无窗口冒烟 | `researchforge-desktop.exe --selftest E:\ResearchForge\workspaces` | 输出 5 个 run 的 events/files/previews JSON，`gapless: true`、`schema: rf.task.event.v1` |
| 窗口真实启动 | `desktop/scripts/capture-window.ps1` | `handle=3017238 title=ResearchForge · 科研工作台 rect=1516x979` |
| 前端运行时错误 | CDP `Runtime.exceptionThrown` + `Log.entryAdded` | **0 条**（`evidence/p0c_ui_console.json`） |
| 历史重启恢复 | `desktop/scripts/probe-history.py --label restart-3` | 4 条历史全在，`p0b-experiment` 打开次数 2→**3** |

---

## 4. 任务三：安全与兼容

### 4.1 已落实

1. **无 Shell 执行面**：前端只有 `invoke(命令名, 参数)`，命令集合在 Rust 侧固定为 11 个；
   唯一的进程操作是 `request_stop` 里的 `taskkill /PID <登记过的 pid> /T /F`，且 PID 只能
   来自“活动任务登记表”——回放模式下登记表为空，因此**不可能被杀**，返回
   `{stopped:false, reason:"no_live_task"}`（截图 `app-09`）。
2. **路径限制**：`safe_rel` 拒绝绝对路径 / `..` / rooted / NUL；`safe_join` 在
   `canonicalize` 后必须仍位于 run 目录内；列表深度 ≤6、条目 ≤600；文本预览上限 256 KiB、
   图片上限 8 MiB。5 个单元测试覆盖穿越与坏 run id。
3. **无 loopback HTTP**：前后端只走 Tauri 进程内 IPC（`invoke`），因此**不需要** per-launch
   token；CSP 已把 `connect-src` 限制为 `self` + `ipc:`，`script-src 'self'`。
   若日后引入 sidecar HTTP，`desktop/README.md` 已写明必须先实现 per-launch token 校验。
4. **取消实现与失败记录保留**：P0-B 的 `TaskSupervisor.cancel(grace_seconds)` 两阶段取消、
   `adapter.hard_stop()`、以及“conversation.interrupt 不能中止阻塞命令（实测 298 s）”
   的失败记录全部保留在 `runtime/` 与 `docs/P0_real_execution.md` §6，本轮未改动。
5. **不把受限写入当隔离**：`docs/P0_dependency_audit.md` 与 UI 观察台“执行安全”第四条
   都明确写着「执行真实 Python/Shell 时需沙箱/容器另行评估」。

### 4.2 仍开放（未解决，不隐瞒）

| 编号 | 问题 | 状态 |
|---|---|---|
| D1 | `lmnr-claude-code-proxy 0.2.0` 为 `LicenseRef-Proprietary` 闭源二进制 wheel，且是 `openhands-sdk` → `lmnr` 的**硬依赖**（非 extra） | **未解决**。本轮未移除依赖、未分发安装包；商业发布前必须与上游确认授权或替换 |
| BLOCK-1 | 模型供应商账号配额/资格问题导致所有可测通道 403/400 | **未解除**。本轮单次复测仍 `403 AccessDenied.Unpurchased`，按指令未做无限重试 |
| BLOCK-2 | 无代码签名证书 | 安装包分发未启用（`bundle.active=false`），不在本阶段范围 |

---

## 5. 未做（明确超范围）

SaaS 账号/支付/会员、技能市场、云服务器部署、AutoResearchClaw 全量集成、
“启动真实任务”的入口（依赖 BLOCK-1）。本轮**没有**为了好看而伪造任何“正在执行”状态。

---

## 6. Token 与费用（真实）

### 6.1 被测系统（OpenHands Agent）本轮用量

| 项 | 值 |
|---|---|
| 本轮新增模型调用 | **0**（P0-C 全程未启动 Agent；`probe_llm_route.py` 单次探测被 403 拒绝，无 token 计费） |
| 累计（P0-B 阶段，参考） | 42,801 prompt / 3,183 completion / 1,388 reasoning / 45,984 total / 9 calls |
| 金额 | **不可计量**：litellm 无 `deepseek-v4-flash-0731` 价格映射 → `cost_is_known: false`，`accumulated_cost` 恒 0。不得把 0 当作“免费” |

### 6.2 开发侧（本会话 harness）用量

来自会话 prompt-cache 账本（575 次请求、21 次上下文压缩）：

| 指标 | 累计 | P0-B 结束时 | **P0-C 增量** |
|---|---|---|---|
| 输入 token | 70.34 M | 34.34 M | **≈ 36.0 M** |
| 其中命中缓存 | 69.56 M（98.9%） | — | — |
| 输出 token | 365.7 K | 227.6 K | **≈ 138.1 K** |
| 请求数 | 575 | 333 | **≈ 242** |

说明：输入总量包含每次请求重发的完整上下文，**不等于计费量**；真正新增内容仅 274.1 K，
压缩重付 500.6 K。P0-C 单位产出：一个可运行的桌面工作台 + 10 张真实截图 + 9 个 Rust 测试
+ 构建链文档，约 36 M 输入 token。

---

## 7. 复现

见 `desktop/README.md`（环境变量、两步构建、selftest、CDP 截图）。关键命令：

```powershell
. .\desktop\scripts\dev-env.ps1
cd desktop; node scripts\build.mjs; npx tsc --noEmit
cd src-tauri; cargo test --release; cargo build --release
.\target\release\researchforge-desktop.exe --selftest E:\ResearchForge\workspaces
```

`src-tauri/.cargo/config.toml` 与 `scripts/local_registry_proxy.py` 只是本机 TLS 限制的
构建期权宜；正常网络下删掉即可回到官方 crates.io。

---

## 8. 下一阶段风险

1. **D1 专有依赖**可能直接阻断商业分发（需法务/替换方案，非工程问题）。
2. **BLOCK-1 模型配额**：桌面端“启动真实任务”入口无法验证，RT-04 的 agent 驱动取消仍 BLOCKED。
3. **WebView2 完整性要求**：企业终端若启用受限令牌/AppContainer，需评估 WebView2 可用性。
4. **停止语义**：conversation 层 interrupt 不中止阻塞命令，产品必须保留“优雅 + 宽限 + 硬停”
   两阶段，且 UI 必须如实显示“已硬停”而非“已优雅停止”。
5. **无签名**：正式分发前需要代码签名与升级通道设计。

---

## 9. 证据索引

| 文件 | 内容 |
|---|---|
| `evidence/screenshots/app-01…app-10*.png` | 10 张真实 WebView2 渲染（会话/轨迹/工具/日志/4 种预览/停止拒绝/历史恢复） |
| `evidence/p0c_ui_console.json` | 前端运行时错误统计（0 条） |
| `evidence/p0c_history_restore.json` | 重启后历史面板真实文本与打开次数 |
| `evidence/screenshots/desktop.png` | `PrintWindow` 抓图（黑屏）— 说明 WebView2 走 DirectComposition，改用 CDP |
| `docs/P0_real_execution.md` | 上游真实执行证据（事件、产物、取消实验） |
| `docs/P0_ACCEPTANCE.md` | P0-A/P0-B 验收结论 |

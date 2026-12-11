# Codex 桌面客户端启动故障 — 修复报告

- 报告生成时间：2026-11-23 15:58 (Asia/Shanghai)
- 目标机器：Windows 11 家庭中文版 10.0.26200 x64，用户 `<user>`（`C:\Users\<user>`）
- 处理方式：直接接管本机执行诊断与修复（同会话非管理员，全部操作均在普通用户权限内完成）
- 结论：**已修复并实测通过**。故障不在 Codex 客户端本体，而在**用户唯一的启动入口被"主题注入"脚本劫持后失效**。

---

## 1. 故障根因（单一、可复现）

任务栏固定图标 `Codex.lnk` 与桌面 `Codex.lnk` 在 2026-10-16 22:49~22:51 被 **Codex Theme Inject / Codex Dream Skin 主题注入程序**改写，启动目标已经不是应用本体，而是一个已不存在的 PowerShell 脚本：

```
%APPDATA%\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Codex.lnk
  → C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe
    -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass
    -File "E:\codex皮肤\Codex-Dream-Skin-Aurora\windows\scripts\start-codex-with-dream-skin.ps1"
```

而 `E:\codex皮肤\Codex-Dream-Skin-Aurora\` 整个目录**已被删除/清空**（`E:\codex皮肤` 存在但条目数 = 0，全盘检索 `start-codex-with-dream-skin.ps1` 无任何命中）。于是：

1. 用户点击任务栏/桌面 Codex 图标 → 只启动了一个 PowerShell 进程；
2. PowerShell 因 `-File` 指向不存在的脚本，立即报错退出（实测 `EXIT: -196608`，错误文本：`The argument '...start-codex-with-dream-skin.ps1' to the -File parameter does not exist.`）；
3. 由于参数含 `-WindowStyle Hidden`，**错误窗口完全不可见**；
4. 系统层面从未产生过 AppX 激活请求 —— 事件日志 `Microsoft-Windows-TWinUI/Operational` 显示，修复前最后一次成功激活 `OpenAI.Codex_2p2nqsd0c76g0!App` 停留在 **2026-11-22 10:28:11**，11-23 当天直到我介入（15:48:11）之前没有任何激活记录。

**用户观感 = "点了图标没反应，Codex 打不开"。**

同时，唯一可用的开始菜单项也在同一时期被手动禁用（`ChatGPT.lnk` → `ChatGPT.lnk.disabled_20261016_2235`），导致机器上**没有任何一个干净的启动入口**，故障被彻底放大。

### 与"客户端自身崩溃"无关的证据

- 应用包 `OpenAI.Codex_26.1117.4957.0_x64__2p2nqsd0c76g0`：`Status=Ok`、`SignatureKind=Store`、3091 个文件、1.876 GB，`app` 目录文件时间统一为 2026-11-21 22:31–22:32（Store 更新安装时间），`resources\app.asar` SHA256 `8A437AAD…ABE90` —— 未发现被皮肤注入改写的痕迹。
- 事件查看器 Application 日志：近 3 小时无任何 ChatGPT/codex 崩溃记录；WER ReportArchive 里当天没有 ChatGPT 转储（只有 2026-11-02 的旧报告）。
- 用系统 AppID 直接激活（`shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App`）8 秒内正常出窗、UI 完整渲染 → 包注册与可执行文件本身健康。

> 附带发现（**不是**本次"打不开"的原因，但解释了崩溃时间点）：2026-11-23 15:37:58 上一个实例（PID 17616）在一次采样请求中被强制终止，日志末行为
> `[AppServerConnection] Codex CLI process exited classifiedAsExpected=false code=1073807364 signal=null`
> （`1073807364` = `0x40010004`，进程被外部/调试方式终止）以及
> `app_server_connection.transport_connect_failed errorMessage="Sign in to ChatGPT to start a durable thread."`
> 崩溃前 1 分钟还出现 `stream disconnected - retrying sampling request (1/5 in 195ms)`（经本地代理 127.0.0.1:10808 访问自定义 provider 的流断开）。这解释了"应用在 15:37 消失"，但**即便它没崩，用户也点不开图标**，因为入口本身就是坏的。

---

## 2. 修复前状态（时间线）

| 时间 | 事件 |
|---|---|
| 2026-10-16 22:35 | 开始菜单 `ChatGPT.lnk` 被改名为 `.disabled_20261016_2235` |
| 2026-10-16 22:49–22:51 | 桌面/任务栏 Codex 快捷方式被改写为皮肤启动脚本 |
| 2026-11-22 10:28:11 | 最后一次成功 AppX 激活（此后一直靠已运行实例，未再走入口） |
| 2026-11-23 15:37:58 | 运行中的实例（PID 17616）被 `0x40010004` 终止 |
| 2026-11-23 15:38:09 | TWinUI 仅记录一条空消息事件 105，**无激活**（用户点了图标） |
| 2026-11-23 15:38:51 | 系统启动时间（LastBootUpTime），之后用户多次点击仍无激活 |
| 2026-11-23 15:47 | 我接手开始诊断 |

修复前机器上相关进程仅 1 个：`codex-windows-sandbox-service`（PID 8448）；服务 `CodexSandboxService.OpenAI.Codex` = `Running / Automatic`。

---

## 3. 执行的修复操作

备份优先、最小改动、只碰快捷方式与启动入口，**未修改任何 Codex 配置、未删除任何用户数据、未改动系统代理/网络安全设置**。

1. **建立备份目录** `C:\Users\<user>\Codex-Recovery-20261123\`，先按字节原样复制将被触碰的全部 `.lnk`：
   - `lnk-originals\taskbar-Codex.lnk`
   - `lnk-originals\desktop-OneDrive-Codex.lnk`
   - `lnk-originals\desktop-Codex-Dream-Skin.lnk`
   - `lnk-originals\desktop-Codex-Dream-Skin-Restore.lnk`
   - 同时快照 `config.toml.before-fix`（4050 B）与计划任务 XML `task-Codex-Dream-Skin-Loopback-Fix.xml` 作为取证基线。
2. **把两个 Codex 快捷方式改回应用本体**（使用系统 AppX 执行别名，与 Store 更新解耦、不会因版本号变化失效）：
   ```
   Target : C:\Users\<user>\AppData\Local\Microsoft\WindowsApps\chatgpt-desktop.exe
   Args   : (空)
   WorkDir: C:\Users\<user>\AppData\Local\Microsoft\WindowsApps
   Icon   : C:\Users\<user>\AppData\Local\OpenAI\Codex\ShortcutIcons\codex-desktop.ico,0
   ```
   共改写 3 处：任务栏 `Codex.lnk`、桌面 `OneDrive\Desktop\Codex.lnk`、并**重建**开始菜单 `ChatGPT.lnk`（原文件已在 10-16 被改名，重建而不是覆盖）。
3. **退役（不删除）两个皮肤快捷方式** —— `Codex Dream Skin.lnk`、`Codex Dream Skin - Restore.lnk` 目标脚本已不存在，移入 `lnk-retired\` 保留原件。
4. 全程执行的脚本存档：`C:\Users\<user>\Codex-Recovery-20261123\fix-launchers.ps1`（可审计、可重放）。

### 未改动的项目（明确声明）

- `C:\Users\<user>\.codex\config.toml`：**未编辑**。仅由应用自身在每次启动时重写一个运行时管道名（见 §5 的 diff 证据）。
- `.codex` 下全部 sqlite（`thread_history_1.sqlite` 238 MB、`logs_2.sqlite` 66 MB、`state_5.sqlite` 11 MB 等）：未移动、未删除、未重建。
- 登录凭据存储：未清除、未触碰。
- 项目目录 / Git 仓库：未触碰（`E:\ResearchForge` 的 `git status` 仍是修复前的既有状态）。
- 系统代理、`hosts`、`CheckNetIsolation` loopback 豁免、计划任务 `Codex Dream Skin Loopback Fix`：**保持原样**，仅导出 XML 备份。
- 启动文件夹里的 `Codex Token 详情小窗.lnk`（`F:\Codex-Token-Overlay`）：目标存在且可用，未动。

---

## 4. 修复后验证（实际执行，非推断）

全部验证均以"直接运行 / 直接激活 / 直接抓窗口位图"的方式完成，日志与截图留档。

| # | 验收项 | 结果 | 证据 |
|---|---|---|---|
| 1 | Codex 进程正常启动 | **PASS** | 3 次冷启动全部成功出进程树：主进程 + 8~10 个子进程（`codex.exe`、`codex-computer-use-swift`、渲染器、GPU 等） |
| 2 | 主窗口正常显示 | **PASS** | 3 次均拿到 `MainWindowTitle='ChatGPT'`、`Responding=True`、`IsWindowVisible=True`、`IsIconic=False`，并用 `PrintWindow` 抓到完整渲染位图（侧栏项目/最近会话、composer 显示 `spark-x2.6 高`、`完全访问`） |
| 3 | 关闭后再次启动（重复启动） | **PASS** | 见下面两组实测 |
| 4 | 原有登录状态与配置保留 | **PASS（范围内）** | `config.toml` 字节级仅差一个运行时管道名；模型 `spark-x2.6`/provider `custom`/reasoning `high`/sandbox `danger-full-access` 全部生效（composer 与 CLI 均显示）；项目与会话列表完整 |
| 5 | 项目与工作区未受损 | **PASS** | `E:\ResearchForge` 的 `git status` 49 项均为修复前既存改动/未跟踪目录，无一由本次修复产生；我的备份目录已移出仓库 |

### 4.1 启动耗时与重复启动实测

| 时刻 | 动作 | 结果 |
|---|---|---|
| 15:48:11 | 系统 AppID 激活（诊断用） | 8 s 出窗，PID 18048 |
| 15:53:44 | 完全退出后，**双击修复后的任务栏图标**冷启动 | **2.2 s** 出窗，单根进程 30624，9 进程 |
| 15:54:5x | 窗口可见时再次点击任务栏图标 | **未产生第二实例**，单根 30624，窗口被唤到前台 |
| 15:55:5x | 发送 `WM_CLOSE`（等价于点 X） | 窗口隐藏、进程保留（托盘常驻，10 进程）→ 符合该应用"关闭到托盘"设计 |
| 15:55:5x | 托盘状态下再次点击任务栏图标 | 同一实例被唤回，窗口重新可见（HWND 199606），**未新增实例** |
| 15:56:11 | 完全退出（进程归零）后点击图标 | **3.5 s** 出窗，PID 17640，日志 `fatal/classifiedAsExpected=false` 计数 **0** |
| 15:56:3x | 运行中再次点击图标 | 单根 17640，9 进程，无重复实例 |
| 15:57:22 | 再次完全退出后点击图标 | **2.3 s** 出窗，PID 11716，单根，0 fatal |

### 4.2 功能级验证（真的能用，不只是"窗口开了"）

- 随包 CLI：`codex-cli 0.171.0-alpha.13` 可执行。
- 真实推理回路（走用户自带 provider）：
  ```
  codex.exe exec --skip-git-repo-check -C %TEMP%\codex_livetest "只回复两个字：可用"
  → model: spark-x2.6 / provider: custom / approval: never / sandbox: danger-full-access
  → 输出：可用   （exit=0，耗时 13.9 s，tokens used 7,177）
  ```
  → 后端 app-server（日志中 `appServerVersion=0.171.0-alpha.13`，`hostId=local state=connected`）与自定义 provider 链路均正常。

### 4.3 配置完整性 diff

```
Compare-Object config.toml.before-fix  .codex\config.toml
=> SKY_CUA_NATIVE_PIPE_DIRECTORY = '\\.\pipe\codex-computer-use-c54de2d2-…'
<= SKY_CUA_NATIVE_PIPE_DIRECTORY = '\\.\pipe\codex-computer-use-ba8671cf-…'
```
唯一差异是应用每次启动自行生成的 random 管道名（文件长度仍为 4050 B），**说明用户配置一字未被我改动**。

---

## 5. 修改文件与备份位置

| 文件 | 变更 | 原件备份 |
|---|---|---|
| `%APPDATA%\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Codex.lnk` | 目标改为 `chatgpt-desktop.exe` | `C:\Users\<user>\Codex-Recovery-20261123\lnk-originals\taskbar-Codex.lnk` |
| `C:\Users\<user>\OneDrive\Desktop\Codex.lnk` | 目标改为 `chatgpt-desktop.exe` | `…\lnk-originals\desktop-OneDrive-Codex.lnk` |
| `%APPDATA%\Microsoft\Windows\Start Menu\Programs\ChatGPT.lnk` | **新建**（原文件 10-16 已被改名，未覆盖） | 原 `.disabled_20261016_2235` 保持原样未动 |
| `C:\Users\<user>\OneDrive\Desktop\Codex Dream Skin.lnk` | 移入退役目录（未删除） | `…\lnk-retired\Codex Dream Skin.lnk` |
| `C:\Users\<user>\OneDrive\Desktop\Codex Dream Skin - Restore.lnk` | 移入退役目录（未删除） | `…\lnk-retired\Codex Dream Skin - Restore.lnk` |
| `C:\Users\<user>\.codex\config.toml` | **未改**（仅被应用自身重写运行时管道名） | `…\config.toml.before-fix` |
| 计划任务 `Codex Dream Skin Loopback Fix` | **未改** | `…\task-Codex-Dream-Skin-Loopback-Fix.xml` |

- 备份根目录：`C:\Users\<user>\Codex-Recovery-20261123\`
- 截图证据：`C:\Users\<user>\Codex-Recovery-20261123\evidence\`
  - `01-first-activation-1548.png`（首次激活，UI 完整）
  - `02-window-render-1554.png`（PrintWindow 直取窗口位图）
  - `03-coldstart-cycle1-1556.png`
  - `04-coldstart-cycle3-1557.png`（最终留存状态）

### 回滚方法（如需）

```powershell
$b='C:\Users\<user>\Codex-Recovery-20261123\lnk-originals'
Copy-Item "$b\taskbar-Codex.lnk" "$env:APPDATA\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Codex.lnk" -Force
Copy-Item "$b\desktop-OneDrive-Codex.lnk" 'C:\Users\<user>\OneDrive\Desktop\Codex.lnk' -Force
# 皮肤快捷方式原样放回：
Copy-Item "$b\desktop-Codex-Dream-Skin.lnk" 'C:\Users\<user>\OneDrive\Desktop\Codex Dream Skin.lnk' -Force
Copy-Item "$b\desktop-Codex-Dream-Skin-Restore.lnk" 'C:\Users\<user>\OneDrive\Desktop\Codex Dream Skin - Restore.lnk' -Force
```
（回滚会恢复到"点击图标无反应"的状态，仅在需要重新做皮肤注入实验时使用。）

---

## 6. 尚未解决的问题 / 残留风险（如实列出）

1. **皮肤工程本体已丢失**：`E:\codex皮肤\Codex-Dream-Skin-Aurora\` 为空，`start-codex-with-dream-skin.ps1`、`start-dream-skin.cmd`、`restore-dream-skin.ps1` 全盘无副本。主题效果无法恢复，只能重建工程。两个皮肤快捷方式已退役保留（未删除），重建后可直接复用其原路径。
2. **旧皮肤注入的系统级残留仍在，按用户要求未清理**：
   - 计划任务 `Codex Dream Skin Loopback Fix`（Ready / 最高权限 / 登录触发，执行 `CheckNetIsolation LoopbackExempt -a -n=OpenAI.Codex_2p2nqsd0c76g0`）；
   - 已存在的 loopback 豁免条目 `openai.codex_2p2nqsd0c76g0`。
   两者对启动无影响；若不再做皮肤注入，可另行决定是否移除（属于网络隔离豁免，本次未擅自改动）。
3. **ChatGPT 云端账号未登录（修复前既有状态，非本次修复造成）**：日志存在
   `Sign in to ChatGPT to start a durable thread.`、`cloud_picker_identity … hasAccount=false`、
   `sa_server_request_failed … status=432 routePattern=/wham/usage`。
   本地 Codex（自定义 provider `spark-x2.6`）工作正常；只有"durable/云端会话、远程控制授权、用量查询"这类需要 OpenAI 账号的功能不可用。若需要，请在应用内重新登录一次 ChatGPT 账号（我不会代填凭据）。
4. **本地代理链路不稳**：`HKCU Internet Settings ProxyServer=127.0.0.1:10808`（v2rayN 3636 / xray 22720 在跑），经代理访问 `gstatic.com/generate_204` 超时；直连用户 provider `maas-api.cn-huabei-1.xf-yun.com` 返回 401（可达）。日志中的 `net::ERR_NETWORK_CHANGED`、`stream disconnected - retrying` 都源自这里。**按要求未改动系统代理设置。**
5. **配置里有 2 个被新版忽略的旧键**（每次启动打印 warning，无功能影响）：
   `computer_use.windows.always_allowed_app_ids`、`disable_response_storage`。未改动，以免触碰用户配置。
6. **一次性异常观察**：15:53:16 那次"托盘隐藏状态下首次点击新图标"曾经起出过第二个实例（root 1300，21 进程）。之后 3 次重复验证（可见态点击、托盘态点击、完全退出后点击）**均未复现**，单实例锁工作正常。判断为旧实例在隐藏瞬间的激活竞态，属应用自身行为，非本次修复引入；未做进一步侵入式干预。
7. **快捷方式指向 `WindowsApps\chatgpt-desktop.exe` 执行别名**：这是与版本号解耦的稳定入口；但若 Store 大版本更新重写了别名或用户后续用第三方工具再次"注入主题"，仍可能再次改坏入口 —— 届时按本报告 §3 步骤 2 重写即可（一条 `WScript.Shell` 改写，脚本已留档）。

---

## 7. 最终状态

```
进程：ChatGPT 主进程 PID 11716，HWND 265140，MainWindowTitle='ChatGPT'，Responding=True，共 10 进程，单实例
服务：CodexSandboxService.OpenAI.Codex = Running / Automatic
窗口：可见、未最小化、UI 完整渲染（项目「科研gaent」、会话列表、composer 'spark-x2.6 高 / 完全访问'）
入口：任务栏 Codex.lnk ✅ / 桌面 Codex.lnk ✅ / 开始菜单 ChatGPT.lnk ✅ 均指向应用本体
后端：app-server 0.171.0-alpha.13 已连接；真实提示词测试返回「可用」(exit=0)
数据：.codex 配置与 sqlite 全部保留；项目目录与 Git 仓库未受影响
```

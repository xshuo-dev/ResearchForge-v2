# ResearchForge Desktop — UI 测试与构建报告

日期：2026-12-02
范围：`packages/workbench-ui`、`apps/web`、`apps/desktop`
原则：只记录本次实际执行的命令与原始输出；未执行的项目明确标记 NOT VERIFIED。

---

## 1. 环境

| 项 | 值 |
|---|---|
| 仓库 | `E:\ResearchForge` |
| 分支 | `fix/thesis-workspace-delivery-rc1` |
| HEAD | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| Node | 由 `apps/web` / `apps/desktop` 现有构建脚本使用 |
| Rust | `cargo`（MSVC），release profile |
| 桌面壳 | Tauri 2 + WebView2 |
| 测试进程 | `researchforge-desktop.exe` PID 34924（最终细节优化复测） |

## 2. TypeScript 检查

### 2.1 Web

命令：

```powershell
cd E:\ResearchForge\apps\web
npx tsc --noEmit
```

原始输出：

```text
WEB_TSC_EXIT=0
```

### 2.2 Desktop

命令：

```powershell
cd E:\ResearchForge\apps\desktop
npx tsc --noEmit
```

原始输出：

```text
DESKTOP_TSC_EXIT=0
```

结论：PASS，0 个 TypeScript 错误。

## 3. 前端构建

### 3.1 Web

命令：

```powershell
cd E:\ResearchForge\apps\web
node scripts/build.mjs
```

原始输出（末尾）：

```text
build ok: dist/app.js 7938607 bytes, dist/app.css 161118 bytes
WEB_BUILD_EXIT=0
```

### 3.2 Desktop

命令：

```powershell
cd E:\ResearchForge\apps\desktop
$env:NODE_OPTIONS='--max-old-space-size=8192'
node scripts/build.mjs
```

原始输出（末尾）：

```text
build ok: dist/app.js 7698719 bytes, dist/app.css 161118 bytes
DESKTOP_BUILD_EXIT=0
```

结论：PASS。

## 4. Tauri / Rust 构建

命令：

```powershell
$env:TMP='E:\ResearchForge\.work\tmp'; $env:TEMP=$env:TMP
$env:CARGO_HOME='C:\Users\<user>\.cargo'
$env:RUSTUP_HOME='E:\ResearchForge\.tools\rustup'
$env:PATH='E:\ResearchForge\.tools\cargo\bin;'+$env:PATH
cd E:\ResearchForge\apps\desktop\src-tauri
cargo build --release -j 2
```

原始输出（末尾）：

```text
Compiling researchforge-desktop v0.1.2-rc1 (E:\ResearchForge\apps\desktop\src-tauri)
Finished `release` profile [optimized] target(s) in 1m 53s
CARGO_EXIT=0
```

结论：PASS。注意：首次构建时旧进程占用 exe，cargo 返回
`failed to remove file ... 拒绝访问 (os error 5)`；结束旧进程后重新构建成功。
该失败已记录，未隐藏。

## 5. 路由核对

命令：

```powershell
cd E:\ResearchForge
node .work\route_check.mjs
```

原始输出：

```text
nav paths: 25
page routes: 25
nav without page: []
page without nav: []
```

结论：PASS。25 个导航项全部对应真实页面组件，没有虚假导航。

## 6. 真实桌面运行

启动命令（环境变量用于隔离测试状态）：

```powershell
$env:RF_STATE_DIR='E:\ResearchForge\.work\ui_dark_state'
$env:RF_WEBVIEW_DATA_DIR='E:\ResearchForge\.work\webview2_ui_dark6'
$env:WEBVIEW2_USER_DATA_FOLDER='E:\ResearchForge\.work\webview2_ui_dark6'
Start-Process 'E:\ResearchForge\apps\desktop\src-tauri\target\release\researchforge-desktop.exe'
```

进程信息：

```text
Id       MainWindowTitle
--       ---------------
34924    ResearchForge · 科研工作台
```

运行时真实状态（截图可见）：

- 顶栏：`实时执行已连接`、`deepseek-flash`。
- 总览：`执行器 实时执行已连接`。
- 运行时页：Python `3.12.14`、sidecar `127.0.0.1:61697`、PID `10520`、
  `DEEPSEEK_API_KEY 未设置: Agent 回合不可用`。
- 对话页：阶段状态 `等待输入`；模型选择为 `自动（默认）`；中栏不再重复
  Runtime/Model 状态。

这些状态来自实际 bootstrap / sidecar 数据，不是静态假状态。

## 7. 页面截图证据

本次共截取 25 个路由页面 + 4 个分辨率/关键页复测。细节优化后追加了
`*-refined.png` 证据副本。稳定交付副本位于
`docs/architecture/ui_dark_harness/screenshots/`：

| 文件 | 内容 |
|---|---|
| `conversation-1280x720.png` | 1280×720 三栏对话页 |
| `conversation-1366x768.png` | 1366×768 三栏对话页 |
| `conversation-1440x900.png` | 1440×900 三栏对话页 |
| `conversation-1900x1000.png` | 1920 级可用区对话页 |
| `sidebar-collapsed-1440x900.png` | 侧栏折叠态（折叠按钮可见） |
| `dashboard-1440x900.png` | 总览 |
| `dashboard-1920x1080.png` | 总览（1920 级） |
| `projects-1440x900.png` | 项目 |
| `workflows-1440x900.png` | 执行工作流 |
| `quality-gate-1440x900.png` | 质量门禁 |
| `collaboration-1440x900.png` | 多 Agent 审稿 |
| `research-loop-1440x900.png` | 科研闭环 |
| `evidence-graph-1440x900.png` | 证据图谱 |
| `models-1440x900.png` | 模型中心 |
| `settings-1440x900.png` | 设置 |
| `runtime-1440x900.png` | 运行时 |
| `review-1440x900.png` | 审核 |
| `thesis-1440x900.png` | 论文工作台 |
| `literature-1440x900.png` | 文献 |

细节优化复测副本：

| 文件 | 内容 |
|---|---|
| `conversation-1280x720-refined.png` | 1280×720 复测，底部无裁切 |
| `conversation-1366x768-refined.png` | 1366×768 复测，底部无裁切 |
| `conversation-1440x900-refined.png` | 1440×900 复测，右栏工具调用完整可见 |
| `conversation-1900x1000-refined.png` | 1900×1000 复测 |
| `sidebar-collapsed-1440x900-refined.png` | 折叠态品牌区与按钮位置修复 |
| `window-titlebar-1440x900.png` | 完整窗口，含 Windows 深色标题栏 |
| `settings-light-1440x900.png` | 浅色主题设置页 |
| `models-1440x900-refined.png` 等 | 8 个关键页面的深色复测 |

其余页面（知识库、AI 写作、科研能力、PDF 阅读、证据、科研任务、技能、
MCP 集成、工具管理、智能体设置、用量与计费）的原始截图在
`E:\ResearchForge\.work\ui-page-*.png`，本次已逐页目视核对深色主题一致。

## 8. 未执行项

### 8.1 ESLint

仓库根目录、`apps/web`、`apps/desktop` 均未发现 ESLint 配置，
`node_modules/eslint` 不存在。未执行 ESLint。

状态：`NOT VERIFIED`（缺少工具链，不是代码失败）。

### 8.2 自动化组件测试

`package.json` 没有组件测试脚本，仓库未安装 Vitest/Jest/Testing Library。
本次以 TypeScript 检查、构建、路由核对和真实桌面截图替代。

状态：`NOT VERIFIED`（缺少测试框架）。

### 8.3 全量 Python/后端测试

本任务只改 UI，未改 Runtime、Durable、Schema、Provider。未重复执行
RC21 全量 Python 测试；历史结果见 `docs/architecture/master_release/`。

状态：`NOT RUN`（与本次 UI 变更无直接关系）。

## 9. 回归与保护

- 未执行 `git reset`、`git clean`、`git restore .`、`git checkout -- .`、
  `git rebase`、`git merge`。
- 未创建 commit，未 push。
- 改造前备份：`E:\ResearchForge_Backups\RF_UI_DARK_2_0\ui_before\`
  （100 个文件，1,465,660 bytes）。
- 改造前 `git status --short -uall`：454 项（28 M / 426 ?? / 0 D）。
- 改造后 `git status --short -uall`：479 项（33 M / 446 ?? / 0 D）。
- 增量来自 UI 改造文件、验收文档和截图；没有删除项。

## 10. 结论

| 检查 | 结果 |
|---|---|
| Web TypeScript | PASS |
| Desktop TypeScript | PASS |
| Web build | PASS |
| Desktop build | PASS |
| Tauri/Rust release build | PASS |
| 路由完整性 | PASS |
| 真实桌面启动 | PASS |
| 深色主题逐页目视 | PASS |
| ESLint | NOT VERIFIED |
| 自动化组件测试 | NOT VERIFIED |

## 11. 细节优化复测（2026-12-02）

本轮只调整 UI 密度与状态呈现，未修改 Runtime、Durable、Schema、Provider。

### 11.1 改动

- 对话中栏移除重复的 Runtime/Model 状态，只保留阶段状态与当前任务；
  Composer 顶部改为模型选择 + `Enter 发送 · Shift+Enter 换行` 提示。
- 左右栏卡片头、空态、图标尺寸统一压缩；右栏增加稳定滚动条与
  `工具调用` 最大高度，1440×900 下工具调用卡片完整可见。
- 主按钮禁用态改为中性底色 + 可读文字，不再使用低透明度蓝色。
- `@media (max-height: 780px)` 隐藏侧栏「本地历史」，避免 720/768 高度下
  文本被底栏裁切；运行记录与导航仍可滚动。
- 折叠侧栏保留 0.78 缩放品牌标识，品牌区最小高度 62px，折叠按钮不再
  上浮到标题栏。
- 证据图谱卡片标题 `Claims` 改为中文「论点」。

### 11.2 实测

```text
WEB_TSC_EXIT=0
DESKTOP_TSC_EXIT=0
build ok: dist/app.js 7938607 bytes, dist/app.css 161118 bytes
build ok: dist/app.js 7698719 bytes, dist/app.css 161118 bytes
Finished `release` profile [optimized] target(s) in 1m 53s
```

路由与溢出检查（CDP，真实桌面窗口）：

```text
nav items: 25
all routes rendered: true
routes with horizontal overflow > 0: 0
```

Composer 底边实测：

```text
1280×720  client 1264×681  composer bottom 669
1366×768  client 1350×729  composer bottom 717
1440×900  client 1424×861  composer bottom 845
1900×1000 client 1884×961  composer bottom 945
```

交互复测：

```text
sidebar collapse/expand: PASS
right panel collapse/expand: PASS
theme dark -> light -> dark: PASS
composer input -> send enabled: PASS
```

### 11.3 结论

细节优化复测：PASS。125%/150% 缩放与 4K 仍未逐页实测；§12 进一步确认本机
DPI 固定为 96、最大 1920×1080，无法真实切换，因此统一改为 `NOT VERIFIED`。
ESLint 与自动化组件测试仍为 `NOT VERIFIED`。

---

## 12. UI 2.0 冻结复测（2026-12-02）

本节为 UI 2.0 纳入基线前的最后一轮独立复测。所有命令均在本机真实执行，
桌面进程 PID `31208`，窗口标题 `ResearchForge · 科研工作台`。

### 12.1 构建与类型检查

```text
apps/web  npx tsc --noEmit          -> exit 0
apps/desktop npx tsc --noEmit       -> exit 0
apps/web  node scripts/build.mjs    -> build ok: dist/app.js 7938559 bytes, dist/app.css 161106 bytes
apps/desktop node scripts/build.mjs -> build ok: dist/app.js 7698671 bytes, dist/app.css 161106 bytes
apps/desktop/src-tauri cargo build --release -> Finished release profile in 1m 47s
```

### 12.2 25 个导航页面

逐个点击侧栏 `button.rf-nav-item`，等待渲染后记录路由、标题和溢出：

```text
nav items: 25
routes rendered: 25/25
missing title: 0
document horizontal overflow > 0: 0
page-scroll horizontal overflow > 0: 0
```

路由清单：`conversation`、`dashboard`、`projects`、`workflows`、`review`、
`quality-gate`、`collaboration`、`research-loop`、`knowledge`、`thesis`、`writing`、
`literature`、`capabilities`、`pdf`、`evidence`、`evidence-graph`、`research`、
`skills`、`mcp`、`market`、`models`、`agent`、`runtime`、`usage`、`settings`。

### 12.3 Composer 固定位置

| 外框 | 客户区 | Composer 底边 | 底部留白 | 横向溢出 |
|---|---|---|---|---|
| 1280×720 | 1264×681 | 669 | 12px | 0 |
| 1366×768 | 1350×729 | 717 | 12px | 0 |
| 1440×900 | 1424×861 | 845 | 16px | 0 |
| 1900×1000 | 1884×961 | 945 | 16px | 0 |

### 12.4 侧栏、滚动与键盘

```text
sidebar width: 248 -> 64 (collapsed) -> 248 (restored)
collapse button title: 收起侧栏 -> 展开侧栏 -> 收起侧栏
nav scroll: scrollHeight 980 / clientHeight 631 / overflow-y auto
textarea long text: clientHeight 63 / scrollHeight 2611 / scrollTop 2548
models page scroll: clientHeight 909 / scrollHeight 1105 / scrollTop 196
Enter: defaultPrevented = true
Shift+Enter: defaultPrevented = false
Tab: focus moved from textarea to select.rf-select
Composer placeholder: 描述你的研究目标或任务…（单行，不再重复键盘提示）
```

### 12.5 对比度修复

初测发现侧栏分组标签/底部文字 `--rail-text-mute: #657083` 在 `#0D1118` 上
对比度约 `3.78:1`，低于正文可读性目标。改为 `#7b869a` 后复测：

```text
RESEARCH OS · DESKTOP : 5.15
rf-nav-group-label     : 5.15
侧栏底部文字            : 5.15
rf-nav-item            : 15.96
rf-card-title          : 15.15
```

修改文件：`packages/workbench-ui/src/tokens.css`（仅 `--rail-text-mute`）。

### 12.6 Windows 显示环境

```text
DPI_X=96 DPI_Y=96
SCREEN=\\.\DISPLAY1 BOUNDS=1920x1080 PRIMARY=True
NVIDIA GeForce RTX 4060 Laptop GPU 1920x1080@60
```

因此 Windows 125% / 150% 缩放与 4K（3840×2160）无法在本机真实切换。
本轮不以 CSS 缩放冒充系统 DPI 测试，统一标记 `NOT VERIFIED`。

### 12.7 发布相关复测

```text
tests/integration/test_rc21_python_execution_boundary.py -> 6 passed in 10.54s
NSIS silent install (/S /D=...) -> exit 2, 未落地任何文件
NSIS silent install (/S 默认目录) -> exit 2, 未落地任何文件
DEEPSEEK_API_KEY -> UNSET
ARK_API_KEY -> SET(len=46)，付费调用未授权，未发起请求
```

### 12.8 结论

UI 2.0 核心范围 **PASS 并冻结**。ESLint、自动化组件测试、Windows 高 DPI/4K
仍为 `NOT VERIFIED`；NSIS 安装与真实模型调用仍为 `BLOCKED/PARTIAL`，不影响
UI 冻结，但继续作为 v1.0.0 发布门禁。

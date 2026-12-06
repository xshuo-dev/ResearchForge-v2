# ResearchForge Desktop — Dark Harness Design System 2.0

日期：2026-12-02
范围：`packages/workbench-ui`（桌面端与 Web 端共用同一套 UI 包）
定位：Professional AI Agent Harness / Research Engineering Console

---

## 1. 设计目标

把原先「浅色蓝白 SaaS 后台」的整体观感，升级为专业深色 Agent 工作台：

- 深色是默认主题，浅色作为可选偏好保留。
- 所有颜色、间距、字号、圆角、阴影统一来自 `tokens.css`。
- 页面之间不再出现第二套黑色（历史遗留的 `#121926` 等硬编码已全部映射为语义 token）。
- 运行状态、模型路由、任务与工具调用必须来自真实数据，不使用静态假状态。

## 2. 色板

### 2.1 基础表面（Dark，默认）

| Token | 值 | 用途 |
|---|---|---|
| `--bg` | `#090B10` | 主背景 / 画布 |
| `--bg-elev` | `#0D1118` | 顶栏、侧栏（`--rail-bg` 同值） |
| `--panel` | `#111722` | 卡片、面板 |
| `--panel-2` | `#151B25` | 次级面板、表头、输入区 |
| `--panel-3` | `#1C2431` | 悬浮态、标签底 |
| `--panel-hover` | `#202A39` | Hover |
| `--inset` | `#0B0F16` | 代码块 / 日志内嵌区 |
| `--line` | `#283142` | 主边框 |
| `--line-strong` | `#36435A` | 强调边框、滚动条 |
| `--line-faint` | `#1B2330` | 分隔线 |

### 2.2 文本

| Token | 值 | 用途 |
|---|---|---|
| `--text` | `#E8ECF3` | 主文本 |
| `--text-dim` | `#929BAA` | 次级文本 |
| `--text-mute` | `#657083` | 弱化文本、占位符 |
| `--text-on-brand` | `#0B0E14` | 亮色底上的文字 |

### 2.3 语义色

| Token | 值 | 用途 |
|---|---|---|
| `--accent` / `--brand` | `#7C9CFF` | 主强调、选中态、主按钮 |
| `--ok` | `#36C98F` | 成功 / 在线 / 已完成 |
| `--warn` | `#E7AD52` | 警告 / 等待授权 |
| `--bad` | `#F16B72` | 错误 / 失败 |
| `--info` | `#68A5F5` | 信息 / 运行中 |

每个语义色配套 `-soft`（底色，约 14% 透明度）与 `-line`（边框，约 34% 透明度）：
`--ok-soft` / `--ok-line`、`--warn-soft` / `--warn-line`、`--bad-soft` / `--bad-line`、
`--info-soft` / `--info-line`。

### 2.4 侧栏专用

侧栏不复用正文面板色，而是独立一组 `--rail-*`：

| Token | Dark | 说明 |
|---|---|---|
| `--rail-bg` | `#0D1118` | 侧栏底色 |
| `--rail-bg-deep` | `#0A0E14` | 折叠态/底部区 |
| `--rail-text` | `#929BAA` | 普通项 |
| `--rail-text-strong` | `#E8ECF3` | 选中/Hover |
| `--rail-text-mute` | `#657083` | 分组标题 |
| `--rail-hover` | `rgba(255,255,255,.05)` | Hover |
| `--rail-active-bg` | `rgba(124,156,255,.12)` | 选中底 |
| `--rail-active-line` | `#7C9CFF` | 选中左侧强调线 |
| `--rail-line` | `#1D2534` | 侧栏分隔线 |

## 3. 浅色主题

`[data-theme="light"]` 重新映射同一批语义 token（背景 `#F5F7FA`、面板 `#FFFFFF`、
强调 `#315C91` 等），组件不需要第二套样式。侧栏在浅色下保持深蓝（`#172B4D`），
维持 Harness 的视觉锚点。

主题选择写入 `localStorage`，键为 `rf-workbench-theme.v2`。
键升级的原因：旧版本默认浅色，历史偏好会覆盖新的深色默认值；v2 键保证
升级后首次启动进入深色，用户切换后仍然持久化。

## 4. 字体与字号

| Token | 值 | 用途 |
|---|---|---|
| `--sans` | Segoe UI / Microsoft YaHei UI / PingFang SC | 正文 |
| `--mono` | Cascadia Mono / JetBrains Mono / Consolas | 代码、日志、ID |
| `--fs-2xs` | 10.5px | 时间戳、日志元信息 |
| `--fs-xs` | 11.5px | 辅助文本、Badge |
| `--fs-sm` | 12.5px | 表格、列表 |
| `--fs-md` / `--fs-body` | 13.5px | 正文 |
| `--fs-lg` | 15px | 页面标题（顶栏） |
| `--fs-xl` | 18px | 页面内标题 |
| `--fs-2xl` | 22px | 大标题 |

行高：`--lh-tight: 1.35`、`--lh-body: 1.6`。

## 5. 间距、圆角、阴影

- 间距阶：`--sp-1..8` = 4 / 6 / 8 / 12 / 16 / 20 / 24 / 32 px。
- 圆角：`--radius-xs: 3px`、`--radius-sm: 5px`、`--radius: 8px`、
  `--radius-lg: 10px`、`--radius-pill: 999px`。输入框、按钮、卡片统一使用
  `--radius` / `--radius-sm`，不再使用大圆角 SaaS 风格。
- 阴影：`--shadow-xs/sm/md/lg`，深色下以黑色透明度表达层级，不使用发光。
- 焦点：`--focus-ring: 0 0 0 3px rgba(124,156,255,.38)`。

## 6. 布局常量

| Token | 值 |
|---|---|
| `--sidebar-w` | 248px |
| `--sidebar-w-collapsed` | 64px |
| `--topbar-h` | 52px |
| `--inspector-w` | 344px |
| `--content-max` | 1440px |

## 7. 使用规则

1. 新增样式只允许使用 `var(--…)`，禁止硬编码十六进制颜色（`#fff` 仅允许出现在
   实心语义色按钮的文字上）。
2. 同一语义只用同一 token：在线状态用 `--ok`，等待授权用 `--warn`，失败用 `--bad`。
3. 日志、代码、ID、哈希使用 `--mono`；界面文案使用 `--sans`。
4. 不使用大面积高饱和渐变、不使用外发光、不为装饰而堆叠卡片。
5. 状态颜色必须来自真实数据；没有数据时显示空态，不显示伪造的「正常」。

## 8. 落地文件

- `packages/workbench-ui/src/tokens.css` — 唯一 token 源。
- `packages/workbench-ui/src/styles.css` — 组件与页面样式，只消费 token。

历史遗留的旧后台样式（`.panel`、`.chip`、`.badge`、`.terminal-card` 等）仍然存在，
但其硬编码色已整体替换为语义 token，因此在深色/浅色主题下都与新设计系统一致。

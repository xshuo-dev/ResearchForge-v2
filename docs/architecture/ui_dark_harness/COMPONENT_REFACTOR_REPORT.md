# ResearchForge Desktop — 组件改造报告（Dark Harness 2.0）

日期：2026-12-02
代码位置：`packages/workbench-ui/src`

---

## 1. 改造边界

本任务只改 UI/UX 与前端展示状态：

- 不修改 Runtime、Durable Task、SQLite Schema、Provider Gateway。
- 不修改模型配置或 DeepSeek 官方 API 配置。
- 不改变页面业务请求参数和返回契约。
- 保留工作区既有 33 个已修改文件与 446 个未跟踪文件（`git status --short -uall`）。

## 2. 新增公共组件

文件：`components/ui/Harness.tsx`（新增）

| 组件 | 用途 | 关键点 |
|---|---|---|
| `RuntimeStatus` | 顶栏与对话页的运行时状态 | `mode` 只接受 `live / degraded / offline / checking`；颜色来自 `--ok / --warn / --bad` |
| `ModelBadge` | 当前模型/路由标识 | 只展示真实 `model` 或「自动路由」，不伪造模型名 |
| `ExecutionStatus` | Pending / Running / Completed / Failed / Cancelled / Waiting Approval | 与真实任务状态映射，不使用静态假数据 |
| `ToolCallItem` | 工具调用紧凑可展开项 | 展示工具名、时间、参数/观察/错误；长内容折叠 |
| `ExecutionLog` | 执行日志列表 | 等宽字体、时间戳、状态点；空态明确 |

导出：`components/ui/index.ts` 增加上述组件，页面统一从 `../ui` 引入。

## 3. 壳层改造

### 3.1 `Workbench.tsx`

- 默认主题改为深色：`useState<Theme>("dark")`。
- 主题键升级为 `rf-workbench-theme.v2`，避免旧版浅色偏好覆盖新默认。
- `runtimeMode()` 把 `boot.app.mode` 映射为 `RuntimeMode`，顶栏显示真实连接状态。
- 通过 `getProviderStatus?.()` 拉取真实 Provider 状态，向顶栏传 `model`。
- 顶栏新增当前项目、设置入口；保留原有路由、LiveClient、Toast、侧栏折叠逻辑。

### 3.2 `components/Topbar.tsx`

重写为紧凑工作区 Header：

- 左：页面名称 + 页面描述。
- 中：当前项目（`未选择项目` 时明确显示为空）。
- 右：`RuntimeStatus`、`ModelBadge`、通知、主题切换、设置。
- 删除旧 `status` prop，避免顶栏显示与真实状态脱节的静态文案。

### 3.3 `components/WorkbenchContext.tsx`

- 增加 `currentProject` / `setCurrentProject`，供顶栏和页面共享当前项目上下文。
- 不改变既有 `client / live / boot / runs / navigate` 契约。

### 3.4 `components/Sidebar.tsx`

- 增加 `activeRef` + `scrollIntoView({ block: "nearest" })`。
- 当 25 个导航项超过视口高度时，当前路由自动滚入可见区域。
- 保留原有运行记录、本地历史、折叠、清空历史逻辑。

### 3.5 `lib/nav.ts`

- 分组统一为：工作台 / 科研与写作 / 扩展与集成 / 系统。
- `market` 显示名改为「工具管理」。
- `models` 归入「扩展与集成」。
- 25 个路由全部保留，未新增不可访问导航。

## 4. 对话页改造

文件：`components/pages/ConversationWorkspace.tsx`

- 三栏布局：左「新建对话 / 历史对话 / 快捷入口」，中「消息 / 计划 / Composer」，右「当前项目 / 任务 / 调度 Agent / 工具调用 / 执行日志」。
- `PageBody className="rf-conv-page"`，中栏消息区独立滚动，Composer 固定在底部。
- 顶栏状态条使用 `RuntimeStatus` + `ModelBadge`，替换内联状态标签。
- 右栏新增：
  - 「工具调用」：解析真实 `tool_name / action / observation / error` 事件，使用 `ToolCallItem`。
  - 「执行日志」：使用 `ExecutionLog` 展示时间、事件、状态。
- 删除未使用的 `eventTone` import，避免类型/构建告警。

## 5. 样式系统改造

### 5.1 `tokens.css`

- 深色成为默认 `:root`，浅色改为 `[data-theme="light"]` 覆盖。
- 新增 `--ok-line / --warn-line / --bad-line / --info-line`。
- 新增侧栏专用 `--rail-*` 组，侧栏不再复用正文面板色。
- 新增 `--fs-2xs`、`--topbar-h: 52px`、`--sidebar-w: 248px`、`--content-max: 1440px`。
- 圆角统一为 `--radius: 8px`，避免大圆角 SaaS 观感。

### 5.2 `styles.css`

- 历史硬编码色（`.panel`、`.chip`、`.badge`、`.terminal-card` 等）全部映射为语义 token。
- 修复字面量 `\n` 缺陷。
- 新增 Harness 组件样式段：运行状态、模型徽标、工具调用、执行日志、状态徽标。
- 新增 `.rf-muted / .rf-form-grid / .rf-form-error / .rf-tool-desc / .rf-tool-hash`。
- 修正 `.rf-kv-list` 的 `li` 布局错位。
- 侧栏 `.rf-side-foot-row` 增加截断，避免长路径撑破侧栏。
- 折叠态折叠按钮改为 `right: -10px`，并隐藏品牌图标，避免按钮被裁切或与 Logo 重叠。
- 对话页固定高度三栏；消息区滚动，Composer 固定在底部。
- 新增 `@media (max-width: 1360px)`：220px / 1fr / 260px，解决 1280×720 下中栏仅 344px 的问题。
- 新增 `@media (max-height: 780px)`：压缩侧栏运行/历史列表，保证 720p 下底部信息可见。

## 6. 未改动但已确认的既有改动

以下文件在本次 UI 任务开始前就处于已修改状态，属于既有 RC21 产品化工作，
本任务没有回退或覆盖：

- `components/pages/Models.tsx`
- `components/pages/Projects.tsx`
- `lib/icons.tsx`
- `components/pages/Capabilities.tsx`、`Collaboration.tsx`、`EvidenceGraph.tsx`、
  `LiteratureLibrary.tsx`、`QualityGate.tsx`、`ResearchLoop.tsx`（未跟踪的新页面）

这些页面通过同一套 token 和公共组件自动获得深色主题，未另写一套 CSS。

## 7. 组件复用核对

| 公共组件 | 使用位置 |
|---|---|
| `Sidebar` | 全部 25 页 |
| `Topbar` | 全部 25 页 |
| `PageHeader` / `PageBody` / `PageGrid` | 全部页面 |
| `DataCard` / `EmptyState` / `ErrorState` / `LoadingState` | 全部页面 |
| `RuntimeStatus` | 顶栏、对话页 |
| `ModelBadge` | 顶栏、对话页 |
| `ExecutionLog` / `ToolCallItem` | 对话页右栏 |
| `StatusBadge` | 表格、任务、审批、空态 |

未发现页面私有一套 `--bg` / `--panel` 覆盖；页面级 CSS 只做布局，不做第二套配色。

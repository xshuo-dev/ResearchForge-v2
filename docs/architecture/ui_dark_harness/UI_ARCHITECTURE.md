# ResearchForge Desktop — UI Architecture（Dark Harness 2.0）

日期：2026-12-02
代码位置：`packages/workbench-ui/src`

---

## 1. 分层

```
apps/desktop (Tauri 2)                 apps/web (静态/实时 Web)
        │  tauriClient / liveClient            │  webClient / liveWorkbenchClient
        └──────────────┬───────────────────────┘
                       ▼
             packages/contracts/ts        ← 唯一 wire 契约
                       ▼
        packages/workbench-ui/src         ← 全部 UI
          ├── Workbench.tsx               壳层、路由、主题、全局状态
          ├── components/Sidebar.tsx      一级/二级导航 + 运行记录
          ├── components/Topbar.tsx       工作区 Header
          ├── components/ui/*             设计系统组件
          ├── components/pages/*          25 个业务页面
          ├── lib/nav.ts                  导航与路由映射
          ├── lib/router.ts               hash 路由
          └── tokens.css + styles.css     设计系统
```

UI 包不直接访问文件系统、Tauri IPC 或网络；所有数据通过
`WorkbenchClient`（全局）与 `LiveClient`（本地运行时）注入，保证
「数据从哪里来」始终可回答。

## 2. 壳层结构

```
<Workbench>
  <WorkbenchContext.Provider>
    <div class="rf-app-shell" data-theme="dark">
      <Sidebar/>                        248px，可折叠至 64px
      <div class="rf-main">
        <Topbar/>                       52px 工作区 Header
        <main class="rf-page-scroll">
          <Page/>                       路由对应页面
        </main>
      </div>
      <Toast/>
    </div>
  </WorkbenchContext.Provider>
</Workbench>
```

### 2.1 顶栏（WorkspaceHeader）

从左到右：

1. 当前页面名称 + 一句话说明（来自 `lib/nav.ts`）。
2. 当前科研项目（`currentProject`，由页面通过 context 上报；无项目时显示
   「未选择项目」，不伪造）。
3. Runtime 状态（来自 `boot.app.mode` / `boot.app.modeLabel` / `boot.sidecar`）。
4. 模型路由（来自 `client.getProviderStatus()` 的真实 `provider` / `model`）。
5. 设置入口、主题切换、通知。

Runtime 与 Model 使用 `components/ui/Harness.tsx` 中的
`RuntimeStatus` / `ModelBadge`，样式与语义 token 一致。

### 2.2 侧栏（Sidebar）

- 分组：工作台 / 科研与写作 / 扩展与集成 / 系统。
- 25 个路由全部复用现有页面，不存在「点了没反应」的导航项。
- 当前项：左侧 2px 强调线 + 半透明强调底。
- 分组可折叠；导航区独立滚动，切换路由时自动把当前项滚入可视区。
- 底部保留运行记录（真实 `runs`）、本地历史、工作区根、历史存储路径。

### 2.3 主内容区

- `rf-page-scroll` 负责整页滚动；内容最大宽度 1440px 并居中。
- 页面统一使用 `PageHeader` + `PageBody` / `PageGrid` + `DataCard`。
- 对话页例外：`rf-conv-page` 固定高度，内部三栏各自滚动。

## 3. 对话工作区

`components/pages/ConversationWorkspace.tsx`

```
┌ 左栏 280 ─────────┬ 中栏 minmax(0,1fr) ────────┬ 右栏 320 ─────────┐
│ 新建对话           │ 阶段条（阶段/运行时/模型）  │ 当前项目           │
│ 历史对话           │ 运行时提示 / 错误提示       │ 任务执行计划       │
│ 快捷入口           │ 消息列表（可滚动）          │ 调度 Agent         │
│                    │ 研究计划 / 创建结果         │ 工具调用（可展开） │
│                    │ Composer（固定在底部）      │ 执行日志           │
│                    │                            │ 文件变更 / 审批    │
└────────────────────┴────────────────────────────┴────────────────────┘
```

数据来源（全部为真实调用）：

| 区域 | 数据源 |
|---|---|
| 对话列表 | `live.listConversations()` |
| 消息 | `live.getConversation()` / `live.sendConversationMessage()` |
| 计划 | `SendMessageResult.plan` → `live.confirmConversationPlan()` |
| 任务 | `live.listTasks(projectId)` |
| 文件 | `live.listProjectFiles(projectId)` |
| 审批 | `live.listApprovals("pending")` / `live.decideApproval()` |
| 运行时 | `live.runtimeInfo()`，断开时显示「本地执行器未连接」并可重新检测 |
| 工具/日志 | `live.subscribeEvents(taskId)` 的 `rf.task.event.v1` 事件流 |

事件映射：

- `tool.started` / `tool.finished` / `tool.error` → 右栏「工具调用」，
  使用 `ToolCallItem` 展示 `tool_name` 与可展开的 `action` / `observation` / `error`。
- 其余事件（任务生命周期、审批、Agent 消息）→ 右栏「执行日志」，
  使用 `ExecutionLog` 展示时间、类型、状态与消息。

## 4. 状态与真实数据约束

- `RuntimeStatus` 只有 `live / degraded / offline / checking` 四种模式，
  分别映射 `boot.app.mode` 的 `live / replay / failed / 其他`。
- `ModelBadge` 只在 `getProviderStatus()` 成功时渲染；失败时不显示模型，
  而不是显示一个占位模型名。
- 任务、审批、文件、事件均来自本地 sidecar；sidecar 未连接时页面显示
  明确的断开提示，不填充演示数据。

## 5. 组件清单

| 组件 | 位置 | 职责 |
|---|---|---|
| `AppShell`（CSS） | `styles.css` `.rf-app-shell` | 整体两栏布局 |
| `Sidebar` | `components/Sidebar.tsx` | 导航、运行记录、折叠 |
| `Topbar` | `components/Topbar.tsx` | 页面上下文、项目、Runtime、模型 |
| `PageHeader` | `components/pages/Page.tsx` | 页面标题与操作区 |
| `PageBody` / `PageGrid` | `components/pages/Page.tsx` | 内容区与网格 |
| `DataCard` | `components/ui/Data.tsx` | 统一卡片 |
| `StatusBadge` | `components/ui/Data.tsx` | 状态徽标 |
| `EmptyState` / `ErrorState` / `LoadingState` | `components/ui/Data.tsx` | 空/错/载入 |
| `RuntimeStatus` | `components/ui/Harness.tsx` | 运行时状态 |
| `ModelBadge` | `components/ui/Harness.tsx` | 模型路由 |
| `ExecutionLog` | `components/ui/Harness.tsx` | 执行日志 |
| `ToolCallItem` | `components/ui/Harness.tsx` | 可展开工具调用 |
| `Dialog` / `Dropdown` / `Tooltip` / `Toast` | `components/ui/Overlay.tsx` | 浮层 |
| `Composer`（页面内） | `ConversationWorkspace.tsx` | 多行输入、Enter 发送、Shift+Enter 换行、附件、发送/停止 |

## 6. 路由

`lib/nav.ts` 的 25 个 `path` 与 `Workbench.tsx` 的 `PAGES` 一一对应，
校验脚本结果：

```
nav paths: 25
page routes: 25
nav without page: []
page without nav: []
```

未实现的页面不会出现在导航中；`/mcp`、`/models`、`/usage` 等页面在内部
使用 `DevStatus` 明确说明后端能力边界，而不是用空白占位冒充已完成。

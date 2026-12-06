# ResearchForge Desktop — 页面迁移矩阵（Dark Harness 2.0）

日期：2026-12-02
范围：`packages/workbench-ui/src` 的 25 个已注册页面
结论：25/25 路由存在且可由侧栏到达；25/25 页面使用同一套 `tokens.css` /
`styles.css` 语义 token 与公共壳层。页面业务逻辑未在本任务中改写。

---

## 1. 路由与导航核对

自动核对命令：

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

## 2. 页面矩阵

说明：

- `UI 状态` 指深色主题、公共壳层和公共组件是否已统一。
- `业务状态` 指页面原有数据链路；本任务只改 UI，不改变业务语义。
- `证据` 中的截图均来自本次真实桌面进程（页面批量截图 PID 27348，
  最终构建复测 PID 33044；Tauri 2 + WebView2）。

| # | 页面 | 路由 | 导航分组 | UI 状态 | 业务状态 | 关键组件 | 实机证据 |
|---|---|---|---|---|---|---|---|
| 1 | 对话 | `/conversation` | 工作台 | PASS | 既有 LiveClient 对话/项目创建链路 | `ConversationWorkspace`、`RuntimeStatus`、`ModelBadge`、`ToolCallItem`、`ExecutionLog` | `screenshots/conversation-1280x720.png`、`conversation-1366x768.png`、`conversation-1440x900.png` |
| 2 | 总览 | `/dashboard` | 工作台 | PASS | 真实运行记录、sidecar、项目统计 | `PageHeader`、`StatCard`、`Table`、`StatusBadge` | `screenshots/dashboard-1440x900.png`、`dashboard-1920x1080.png` |
| 3 | 项目 | `/projects` | 工作台 | PASS | 既有项目列表/工作区文件 | `PageGrid`、`DataCard`、`EmptyState` | `screenshots/projects-1440x900.png` |
| 4 | 执行工作流 | `/workflows` | 科研与写作 | PASS | 真实本地任务、sidecar 事件流 | `PageBody`、`DataCard`、`StatusBadge` | `screenshots/workflows-1440x900.png` |
| 5 | 审核 | `/review` | 科研与写作 | PASS | 真实审批与科研审核点 | `DataCard`、`EmptyState`、`StatusBadge` | `screenshots/review-1440x900.png` |
| 6 | 质量门禁 | `/quality-gate` | 科研与写作 | PASS | 引用/论点核验、质量评分入口 | `PageHeader`、`DataCard`、`Select` | `screenshots/quality-gate-1440x900.png` |
| 7 | 多 Agent 审稿 | `/collaboration` | 科研与写作 | PASS | 专业审稿人并行审查入口 | `DataCard`、`Select`、`EmptyState` | `screenshots/collaboration-1440x900.png` |
| 8 | 科研闭环 | `/research-loop` | 科研与写作 | PASS | 端到端闭环与断点恢复入口 | `PageHeader`、`DataCard`、`EmptyState` | `screenshots/research-loop-1440x900.png` |
| 9 | 知识库 | `/knowledge` | 科研与写作 | PASS | 项目文件与文献沉淀 | `PageGrid`、`DataCard`、`EmptyState` | `.work/ui-page-57-知识库.png` |
| 10 | 论文工作台 | `/thesis` | 科研与写作 | PASS | 章节、模板、编号、Word 导出 | `PageHeader`、`DataCard`、`Select` | `screenshots/thesis-1440x900.png` |
| 11 | AI 写作 | `/writing` | 科研与写作 | PASS | 既有起草/改写链路 | `PageHeader`、`DataCard` | `.work/ui-page-59-AI_写作.png` |
| 12 | 文献 | `/literature` | 科研与写作 | PASS | 真实文献检索与核验入口 | `PageHeader`、`DataCard`、`EmptyState` | `screenshots/literature-1440x900.png` |
| 13 | 科研能力 | `/capabilities` | 科研与写作 | PASS | 能力注册与执行入口 | `PageHeader`、`DataCard` | `.work/ui-page-61-科研能力.png` |
| 14 | PDF 阅读 | `/pdf` | 科研与写作 | PASS | 项目 PDF 解析与锚点 | `PageHeader`、`DataCard` | `.work/ui-page-62-PDF_阅读.png` |
| 15 | 证据 | `/evidence` | 科研与写作 | PASS | 主张、引文与人工批注 | `PageHeader`、`DataCard` | `.work/ui-page-63-证据.png` |
| 16 | 证据图谱 | `/evidence-graph` | 科研与写作 | PASS | 真实 `evidence_*` 表与溯源 | `PageHeader`、`DataCard`、`EmptyState` | `screenshots/evidence-graph-1440x900.png` |
| 17 | 科研任务 | `/research` | 科研与写作 | PASS | 阶段化科研运行与审核点 | `PageHeader`、`DataCard` | `.work/ui-page-65-科研任务.png` |
| 18 | 技能 | `/skills` | 扩展与集成 | PASS | 已安装技能与启用状态 | `PageGrid`、`DataCard`、`EmptyState` | `.work/ui-page-66-技能.png` |
| 19 | MCP 集成 | `/mcp` | 扩展与集成 | PASS | 只读 MCP 服务器/工具状态（`dev` 标记） | `StatCard`、`DataCard`、`EmptyState` | `.work/ui-page-67-MCP_集成.png` |
| 20 | 工具管理 | `/market` | 扩展与集成 | PASS | 已签名扩展目录与安装 | `PageHeader`、`DataCard` | `.work/ui-page-68-工具管理.png` |
| 21 | 模型中心 | `/models` | 扩展与集成 | PASS | 真实 Provider 配置、sidecar 诊断（`dev` 标记） | `PageHeader`、`StatCard`、`DataCard` | `screenshots/models-1440x900.png` |
| 22 | 智能体设置 | `/agent` | 系统 | PASS | 智能体画像与审批策略 | `PageHeader`、`DataCard` | `.work/ui-page-50-智能体设置.png` |
| 23 | 运行时 | `/runtime` | 系统 | PASS | 真实 sidecar/Python/诊断 | `PageHeader`、`DataCard` | `screenshots/runtime-1440x900.png` |
| 24 | 用量与计费 | `/usage` | 系统 | PASS | 本地用量诊断（`dev` 标记） | `PageHeader`、`DataCard` | `.work/ui-page-52-用量与计费.png` |
| 25 | 设置 | `/settings` | 系统 | PASS | 主题、工作区、应用信息 | `PageHeader`、`DataCard`、`Button` | `screenshots/settings-1440x900.png` |

> 说明：`.work/` 下截图是本次验收的原始采集文件，未纳入源码交付；
> `docs/architecture/ui_dark_harness/screenshots/` 下的 17 张为稳定交付副本。

## 3. 导航分组对照

| 任务要求分组 | 当前实现 | 说明 |
|---|---|---|
| 工作台：对话 / 总览 / 项目 | 一致 | 3 项，顺序一致 |
| 科研与写作：执行工作流 / 审核 / 质量门禁 / 多 Agent 审稿 / 科研闭环 / 知识库 | 一致，并保留论文工作台、AI 写作、文献、科研能力、PDF 阅读、证据、证据图谱、科研任务 | 这些是既有真实路由，未创建虚假导航 |
| 扩展与集成：技能 / MCP 集成 / 工具管理 / 模型中心 | 一致 | `market` 的显示名改为「工具管理」 |
| 系统：系统设置 / 运行记录 | 设置页 + 侧栏底部「运行记录 / 本地历史」 | 运行记录不是独立路由，保留原有侧栏运行历史区 |

## 4. 未实现页面

本次核对未发现「导航存在但页面缺失」的情况：

```text
nav without page: []
page without nav: []
```

因此没有用空白占位冒充已完成页面。若后续新增页面，必须同时更新
`lib/nav.ts` 与 `Workbench.tsx` 的 `PAGES` 映射，并重新运行路由核对。

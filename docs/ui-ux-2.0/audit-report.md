# UI/UX 2.0 审计报告

基线 HEAD：`d2cee39`（tag `ui-ux-2.0-baseline`）

## 1. 当前架构

- 前端：React 18 + TypeScript + Rollup 构建，桌面端通过 Tauri IPC，Web 端通过静态回放 client / live gateway。
- 共享 UI 包：`packages/workbench-ui`。
- 应用入口：
  - 桌面：`apps/desktop/src/main.tsx`
  - Web：`apps/web/src/main.tsx`
- Shell：`packages/workbench-ui/src/Workbench.tsx`
- 路由：`Workbench.tsx` 中 `PAGES` 映射（第 71–99 行），覆盖 `/`、`/conversation`、`/projects`、`/thesis`、`/writing`、`/literature`、`/capabilities`、`/pdf`、`/evidence`、`/evidence-graph`、`/quality-gate`、`/collaboration`、`/research-loop`、`/research`、`/workflows`、`/review`、`/knowledge`、`/skills`、`/mcp`、`/market`、`/models`、`/agent`、`/runtime`、`/usage`、`/settings`、`/welcome`。
- 左侧导航：`packages/workbench-ui/src/components/Sidebar.tsx` + `packages/workbench-ui/src/lib/nav.ts`。
- 顶部栏：`packages/workbench-ui/src/components/Topbar.tsx`。
- 设置页：`packages/workbench-ui/src/components/pages/Settings.tsx`。
- 主题状态：`Workbench.tsx` 第 103 行 `THEME_KEY = "rf-workbench-theme.v2"`，第 144–161 行读取/持久化，主题类型 `light | dark` 定义在 `WorkbenchContext.tsx` 第 12 行。
- 语言状态：`packages/workbench-ui/src/lib/i18n.ts` 第 1744、1784 行，使用 `rf-workbench-locale`。
- 其他本地存储：`Mcp.tsx` 第 34、60 行（MCP 配置）、`agentDraft.ts` 第 18、28 行（草稿，sessionStorage）。

## 2. 可复用组件

`packages/workbench-ui/src/components/ui/` 已有：`Button`、`IconButton`、`Field/Input/Select`、`DataCard`、`StatusBadge`、`EmptyState`、`LoadingState`、`ErrorState`、`Tabs`、`Breadcrumb`、`Dialog/Toast`、`CommandPalette`、`Flow/Timeline`。这些组件应作为 Design System 基础继续扩展，不重复造轮子。

## 3. 重复或分散实现

- `Settings.tsx` 使用 `PageGrid` + `DataCard` 堆砌设置项；没有设置中心专属的左侧分类导航和状态摘要。
- 主题切换在 `Topbar` 和 `Settings` 各有一个入口，但都只调用 `toggleTheme`，没有“跟随系统”模式。
- 工作区信息、应用信息、运行记录分别在 `Settings`、`Runtime`、`Dashboard` 中重复表达，缺乏统一状态卡片规范。
- 多处页面直接使用 `SectionTitle + PageGrid + DataCard`，间距与密度依赖页面自身，页面间一致性不足。

## 4. 当前设计不一致

- 暗色主题现在已改为纯黑背景，但部分页面仍用不同层级背景色，边框密度不统一。
- 部分页面仍是宽屏拉伸卡片流，缺少最大内容宽度和统一页面内边距。
- 设置页像开发配置面板，不是成熟桌面软件的设置中心。
- 导航分组已经存在，但当前视觉层级弱，缺少 “WORKSPACE / RESEARCH / SYSTEM” 的强分组感。
- 异步状态没有统一的超时/错误/成功反馈规范。

## 5. 现有功能与数据来源

- `boot` 来自各 host 的 `client.bootstrap()`，包含 app、root、store、sidecar 等真实数据。
- `provider` 来自 `client.getProviderStatus()`，包含 provider/model/keyPresent 等真实数据。
- `runs` 来自 client 的事件记录；`live` host 通过 sidecar，web 回放来自 sample。
- shell 权限来自 `client.shellPolicy()`；切换通过 `client.setShellPolicy()`，必须保留人工审批语义。
- Python 版本、运行模式、sidecar 信息均来自 `boot.app` / `boot.sidecar`，不得 mock。

## 6. UI 改造风险

- 不得删除未理解的业务代码：各科研页面继续使用 lazy route + `PAGES` 映射。
- 不得改变 `WorkbenchClient` / `LiveClient` 契约。
- 不得改变 sidecar `/v1` API、事件协议、数据库结构。
- Shell 执行权限只能读取/切换真实策略，不能绕过审批。
- 主题持久化 key 必须保持 `rf-workbench-theme.v2`，避免旧用户状态丢失。
- 语言 key 必须保持 `rf-workbench-locale`。

## 7. 处理方案

1. 先建立 Design System CSS 变量和组件规范，再改页面。
2. 设置中心采用双栏结构，按外观/工作区/运行环境/安全/存储/应用信息分组，但数据全部来自真实 client。
3. 导航只调整视觉层级与折叠行为，不修改 NAV_GROUPS 的路由。
4. 页面统一使用 4px spacing scale、统一卡片/状态组件，不做大规模业务重写。
5. 每阶段构建、截图、测试，保留回滚点。
